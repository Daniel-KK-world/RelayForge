import argparse
import hashlib
import hmac
import json
import random
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy import text
from app.database import SessionLocal
from app.models import Delivery, DeliveryAttempt, Endpoint, Event, Outbox
from app.services.redis_client import redis_client, READY_QUEUE
from app.services.url_safety import is_safe_url

LEASE_TTL_SECONDS = 60
POLL_INTERVAL = 0.5
BATCH_SIZE = 10


def sign_payload(secret: str, timestamp: int, raw_body: bytes) -> str:
    msg = f"{timestamp}.".encode() + raw_body
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def classify_error(status_code: int | None, exc: Exception | None) -> str:
    if exc is not None:
        if isinstance(exc, httpx.TimeoutException):
            return "timeout"
        return "connection_error"
    if status_code is None:
        return "unknown"
    if 200 <= status_code < 300:
        return "ok"
    if status_code in (408, 429) or 500 <= status_code < 600:
        return "http_retryable"
    return "http_non_retryable"


def is_retryable(error_class: str) -> bool:
    return error_class in ("timeout", "connection_error", "http_retryable")


def backoff_seconds(attempt_number: int, base: int, cap: int) -> int:
    exp = min(cap, base * (2 ** (attempt_number - 1)))
    return random.randint(0, exp)


def claim_delivery(db, delivery_id: str, worker_id: str):
    now = datetime.now(timezone.utc)
    lease_expires = now + timedelta(seconds=LEASE_TTL_SECONDS)

    row = db.execute(
        text(
            """
            UPDATE deliveries
            SET status = 'in_progress',
                leased_by = :worker_id,
                lease_expires_at = :lease_expires,
                attempt_count = attempt_count + 1
            WHERE id = :delivery_id
              AND status = 'pending'
              AND next_attempt_at <= now()
            RETURNING id, event_id, endpoint_id, attempt_count
            """
        ),
        {
            "worker_id": worker_id,
            "lease_expires": lease_expires,
            "delivery_id": delivery_id,
        },
    ).fetchone()
    db.commit()
    return row


def process_one(db, worker_id: str, delivery_id: str) -> bool:
    claimed = claim_delivery(db, delivery_id, worker_id)
    if not claimed:
        return False

    delivery = db.query(Delivery).filter(Delivery.id == delivery_id).first()
    event = db.query(Event).filter(Event.id == delivery.event_id).first()
    endpoint = db.query(Endpoint).filter(Endpoint.id == delivery.endpoint_id).first()
    
    # SSRF guard: refuse to deliver to internal/private addresses
    safe, reason = is_safe_url(endpoint.url)
    if not safe:
        print(f"[{worker_id}] SSRF blocked delivery {delivery.id}: {reason}", flush=True)
        now = datetime.now(timezone.utc)
        db.add(
            DeliveryAttempt(
                id=uuid.uuid4(),
                delivery_id=delivery.id,
                attempt_number=delivery.attempt_count,
                worker_id=worker_id,
                request_headers={},
                response_status=None,
                response_body_snippet=None,
                duration_ms=0,
                error_class="ssrf_blocked",
                started_at=now,
                finished_at=now,
            )
        )
        delivery.status = "dead_letter"
        delivery.completed_at = now
        delivery.last_error_class = "ssrf_blocked"
        delivery.leased_by = None
        delivery.lease_expires_at = None
        db.commit()
        return True

    timestamp = int(time.time())
    raw_body = json.dumps(
        {
            "id": str(event.id),
            "type": event.event_type,
            "payload": event.payload,
            "created_at": event.created_at.isoformat(),
        }
    ).encode()

    signature = sign_payload(endpoint.secret_current, timestamp, raw_body)

    headers = {
        "Content-Type": "application/json",
        "RelayForge-Event-Id": str(event.id),
        "RelayForge-Delivery-Id": str(delivery.id),
        "RelayForge-Attempt": str(delivery.attempt_count),
        "RelayForge-Timestamp": str(timestamp),
        "RelayForge-Signature": f"t={timestamp},v1={signature}",
    }

    started = datetime.now(timezone.utc)
    status_code = None
    response_snippet = None
    exc_obj = None

    try:
        with httpx.Client(timeout=endpoint.timeout_ms / 1000.0) as client:
            resp = client.post(endpoint.url, content=raw_body, headers=headers)
            status_code = resp.status_code
            response_snippet = resp.text[:1024]
    except Exception as e:
        exc_obj = e

    finished = datetime.now(timezone.utc)
    duration_ms = int((finished - started).total_seconds() * 1000)
    error_class = classify_error(status_code, exc_obj)

    db.add(
        DeliveryAttempt(
            id=uuid.uuid4(),
            delivery_id=delivery.id,
            attempt_number=delivery.attempt_count,
            worker_id=worker_id,
            request_headers={k: v for k, v in headers.items() if k != "RelayForge-Signature"},
            response_status=status_code,
            response_body_snippet=response_snippet,
            duration_ms=duration_ms,
            error_class=error_class,
            started_at=started,
            finished_at=finished,
        )
    )

    if error_class == "ok":
        delivery.status = "succeeded"
        delivery.completed_at = finished
        delivery.last_status_code = status_code
        delivery.last_error_class = None
    elif is_retryable(error_class) and delivery.attempt_count < endpoint.max_attempts:
        delay = backoff_seconds(
            delivery.attempt_count, endpoint.backoff_base_s, endpoint.backoff_cap_s
        )
        delivery.status = "pending"
        delivery.next_attempt_at = finished + timedelta(seconds=delay)
        delivery.last_status_code = status_code
        delivery.last_error_class = error_class

        existing_outbox = (
            db.query(Outbox).filter(Outbox.delivery_id == delivery.id).first()
        )
        if existing_outbox:
            existing_outbox.published_at = None
            existing_outbox.available_at = delivery.next_attempt_at
        else:
            db.add(
                Outbox(
                    delivery_id=delivery.id,
                    available_at=delivery.next_attempt_at,
                    published_at=None,
                )
            )
    else:
        delivery.status = "dead_letter"
        delivery.completed_at = finished
        delivery.last_status_code = status_code
        delivery.last_error_class = error_class

    delivery.leased_by = None
    delivery.lease_expires_at = None

    db.commit()

    print(
        f"[{worker_id}] delivery {delivery.id} -> {delivery.status} "
        f"(attempt {delivery.attempt_count}, status={status_code}, error={error_class})",
        flush=True,
    )
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", default="worker-1")
    args = parser.parse_args()
    worker_id = args.id

    print(f"[{worker_id}] started", flush=True)
    db = SessionLocal()
    try:
        while True:
            try:
                now_ts = time.time()
                due = redis_client.zrangebyscore(
                    READY_QUEUE, 0, now_ts, start=0, num=BATCH_SIZE
                )
                if not due:
                    time.sleep(POLL_INTERVAL)
                    continue

                for delivery_id in due:
                    try:
                        processed = process_one(db, worker_id, delivery_id)
                        if processed:
                            redis_client.zrem(READY_QUEUE, delivery_id)
                    except Exception as e:
                        print(
                            f"[{worker_id}] error processing {delivery_id}: {e}",
                            flush=True,
                        )
                        db.rollback()
            except Exception as e:
                print(f"[{worker_id}] loop error: {e}", flush=True)
                db.rollback()
                time.sleep(POLL_INTERVAL)
    finally:
        db.close()


if __name__ == "__main__":
    main()