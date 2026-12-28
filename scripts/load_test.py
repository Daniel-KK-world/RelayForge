"""
Load test: sends N events concurrently, reports ingest rate and delivery
rate separately. Reuses a single load.test endpoint across runs.

Usage:
    python -m scripts.load_test --events 1000 --concurrency 50
    python -m scripts.load_test --events 1000 --concurrency 50 --reset
"""
import argparse
import asyncio
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy import text
from app.database import SessionLocal

API = "http://127.0.0.1:8000"
API_KEY = "rf_live_testkey123"
RECEIVER_URL = "http://host.docker.internal:9000/hook"
EVENT_TYPE = "load.test"


def reset_load_test_data():
    """Delete all load.test events, deliveries, attempts, outbox, and subscriptions."""
    db = SessionLocal()
    try:
        db.execute(text("""
            DELETE FROM delivery_attempts
            WHERE delivery_id IN (
                SELECT d.id FROM deliveries d
                JOIN events e ON e.id = d.event_id
                WHERE e.event_type = :et
            )
        """), {"et": EVENT_TYPE})
        db.execute(text("""
            DELETE FROM outbox
            WHERE delivery_id IN (
                SELECT d.id FROM deliveries d
                JOIN events e ON e.id = d.event_id
                WHERE e.event_type = :et
            )
        """), {"et": EVENT_TYPE})
        db.execute(text("""
            DELETE FROM deliveries
            WHERE event_id IN (SELECT id FROM events WHERE event_type = :et)
        """), {"et": EVENT_TYPE})
        db.execute(text("DELETE FROM events WHERE event_type = :et"), {"et": EVENT_TYPE})
        db.execute(text("DELETE FROM subscriptions WHERE event_type_pattern = :et"), {"et": EVENT_TYPE})
        db.execute(text("""
            DELETE FROM endpoints
            WHERE url = :url
              AND NOT EXISTS (
                  SELECT 1 FROM subscriptions s WHERE s.endpoint_id = endpoints.id
              )
        """), {"url": RECEIVER_URL})
        db.commit()
        print("reset: cleared load.test data and endpoints")
    finally:
        db.close()


def ensure_single_endpoint() -> str:
    """Reuse existing load.test endpoint if present, otherwise create one."""
    db = SessionLocal()
    try:
        rows = db.execute(
            text("""
                SELECT DISTINCT e.id
                FROM endpoints e
                JOIN subscriptions s ON s.endpoint_id = e.id
                WHERE e.url = :url
                  AND e.status = 'active'
                  AND s.event_type_pattern = :et
                  AND s.active = true
            """),
            {"url": RECEIVER_URL, "et": EVENT_TYPE},
        ).fetchall()
    finally:
        db.close()

    if len(rows) == 1:
        endpoint_id = str(rows[0].id)
        print(f"endpoint (reused): {endpoint_id}")
        return endpoint_id

    if len(rows) > 1:
        print(f"WARNING: {len(rows)} active load.test endpoints found — fan-out will be {len(rows)}x")
        print(f"         Run with --reset to clean up first.")
        return str(rows[0].id)

    with httpx.Client(timeout=30.0) as client:
        r = client.post(
            f"{API}/api/v1/endpoints",
            headers={"Authorization": f"Bearer {API_KEY}"},
            json={"url": RECEIVER_URL, "event_types": [EVENT_TYPE]},
        )
        if r.status_code not in (200, 201):
            raise SystemExit(f"failed to create endpoint: {r.status_code} {r.text}")
        endpoint_id = r.json()["id"]
        print(f"endpoint (created): {endpoint_id}")
        return endpoint_id


async def send_events_async(count: int, run_id: str, concurrency: int):
    sem = asyncio.Semaphore(concurrency)
    sent = 0
    errors = 0

    async with httpx.AsyncClient(timeout=60.0) as client:
        async def one(i: int):
            nonlocal sent, errors
            async with sem:
                try:
                    r = await client.post(
                        f"{API}/api/v1/events",
                        headers={
                            "Authorization": f"Bearer {API_KEY}",
                            "Content-Type": "application/json",
                            "Idempotency-Key": f"load-{run_id}-{i}",
                        },
                        json={"type": EVENT_TYPE, "payload": {"n": i, "run_id": run_id}},
                    )
                    if r.status_code == 202:
                        sent += 1
                    else:
                        errors += 1
                        if errors <= 3:
                            print(f"  ingest error {r.status_code}: {r.text[:200]}")
                except Exception as e:
                    errors += 1
                    if errors <= 3:
                        print(f"  ingest exception: {e}")

        start = time.time()
        await asyncio.gather(*[one(i) for i in range(count)])
        elapsed = time.time() - start

    print(
        f"ingest: {sent}/{count} events in {elapsed:.2f}s "
        f"({sent/elapsed:.1f} events/sec), errors={errors}"
    )
    return sent, elapsed


def wait_for_completion(run_id: str, timeout_s: int = 600):
    db = SessionLocal()
    deadline = time.time() + timeout_s
    last_print = 0
    try:
        while time.time() < deadline:
            remaining = db.execute(
                text("""
                    SELECT count(*) FROM deliveries d
                    JOIN events e ON e.id = d.event_id
                    WHERE e.idempotency_key LIKE :prefix
                      AND d.status IN ('pending', 'in_progress')
                """),
                {"prefix": f"load-{run_id}-%"},
            ).scalar()
            if remaining == 0:
                return True
            now = time.time()
            if now - last_print >= 5:
                print(f"  pending/in_progress: {remaining}")
                last_print = now
            time.sleep(1)
        return False
    finally:
        db.close()


def report(run_id: str, ingest_elapsed: float):
    db = SessionLocal()
    try:
        events_count = db.execute(
            text("SELECT count(*) FROM events WHERE idempotency_key LIKE :prefix"),
            {"prefix": f"load-{run_id}-%"},
        ).scalar()

        rows = db.execute(
            text("""
                SELECT e.created_at,
                       d.completed_at,
                       d.status,
                       EXTRACT(EPOCH FROM (d.completed_at - e.created_at)) AS latency_s
                FROM deliveries d
                JOIN events e ON e.id = d.event_id
                WHERE e.idempotency_key LIKE :prefix
            """),
            {"prefix": f"load-{run_id}-%"},
        ).fetchall()

        total = len(rows)
        succeeded = sum(1 for r in rows if r.status == "succeeded")
        latencies = sorted(float(r.latency_s) for r in rows if r.latency_s is not None)

        def pct(p):
            if not latencies:
                return float("nan")
            idx = min(int(len(latencies) * p), len(latencies) - 1)
            return latencies[idx] * 1000

        first_created = None
        last_completed = None
        if rows:
            created = [r.created_at for r in rows]
            completed = [r.completed_at for r in rows if r.completed_at]
            first_created = min(created)
            last_completed = max(completed) if completed else None

        delivery_span = None
        if first_created and last_completed:
            delivery_span = (last_completed - first_created).total_seconds()

        fan_out = total / max(events_count, 1)

        print()
        print(f"=== results ({run_id}) ===")
        print(f"events ingested:  {events_count}")
        print(f"deliveries:       {total}")
        print(f"fan-out factor:   {fan_out:.2f} (1.0 = one endpoint per event; higher = duplicate subscriptions)")
        print(f"succeeded:        {succeeded}  ({100*succeeded/max(total,1):.1f}%)")
        print(f"ingest rate:      {events_count/ingest_elapsed:.1f} events/sec")
        if delivery_span:
            print(f"delivery window:  {delivery_span:.2f}s (first created -> last completed)")
            print(f"delivery rate:    {succeeded/delivery_span:.1f} deliveries/sec")
        print(f"p50 latency:      {pct(0.50):.1f} ms")
        print(f"p95 latency:      {pct(0.95):.1f} ms")
        print(f"p99 latency:      {pct(0.99):.1f} ms")
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--reset", action="store_true", help="delete load.test data first")
    args = parser.parse_args()

    if args.reset:
        reset_load_test_data()

    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    print(f"run_id = {run_id}")

    ensure_single_endpoint()

    sent, ingest_elapsed = asyncio.run(
        send_events_async(args.events, run_id, args.concurrency)
    )

    print(f"waiting for {sent} deliveries to settle...")
    ok = wait_for_completion(run_id, timeout_s=600)
    if not ok:
        print("TIMEOUT")

    report(run_id, ingest_elapsed)


if __name__ == "__main__":
    main()