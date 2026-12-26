import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text
from app.database import SessionLocal
from app.services.redis_client import redis_client, READY_QUEUE

POLL_INTERVAL = 10.0  # seconds


def reap_once(db) -> int:
    """
    Find in_progress deliveries with expired leases, set them back to pending,
    and re-add them to Redis so a worker picks them up again.
    """
    rows = db.execute(
        text(
            """
            UPDATE deliveries
            SET status = 'pending',
                leased_by = NULL,
                lease_expires_at = NULL
            WHERE status = 'in_progress'
              AND lease_expires_at IS NOT NULL
              AND lease_expires_at < now()
            RETURNING id, next_attempt_at
            """
        )
    ).fetchall()

    if not rows:
        return 0

    # Re-add to Redis ZSET with score = now (so they're immediately due)
    now_ts = time.time()
    payload = {str(r.id): now_ts for r in rows}
    redis_client.zadd(READY_QUEUE, payload)

    db.commit()
    return len(rows)


def main():
    print("[reaper] started", flush=True)
    db = SessionLocal()
    try:
        while True:
            try:
                reaped = reap_once(db)
                if reaped:
                    print(f"[reaper] requeued {reaped} deliveries with expired leases", flush=True)
            except Exception as e:
                print(f"[reaper] error: {e}", flush=True)
                db.rollback()
            time.sleep(POLL_INTERVAL)
    finally:
        db.close()


if __name__ == "__main__":
    main()