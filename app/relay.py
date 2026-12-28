import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text
from app.database import SessionLocal
from app.services.redis_client import redis_client, READY_QUEUE

POLL_INTERVAL = 1.0


def relay_once(db) -> int:
    rows = db.execute(
        text("""
            SELECT id, delivery_id, available_at
            FROM outbox
            WHERE published_at IS NULL
            ORDER BY id
            LIMIT 500
            FOR UPDATE SKIP LOCKED
        """)
    ).fetchall()

    if not rows:
        db.commit()  # close the transaction — releases any FOR UPDATE locks
        return 0

    payload = {str(r.delivery_id): r.available_at.timestamp() for r in rows}

    try:
        redis_client.zadd(READY_QUEUE, payload)
    except Exception as e:
        print(f"[relay] redis error: {e}", flush=True)
        db.rollback()
        return 0

    ids = [r.id for r in rows]
    db.execute(
        text("UPDATE outbox SET published_at = now() WHERE id = ANY(:ids)"),
        {"ids": ids},
    )
    db.commit()
    return len(rows)


def main():
    print("[relay] started", flush=True)
    db = SessionLocal()
    try:
        while True:
            try:
                moved = relay_once(db)
                if moved:
                    print(f"[relay] moved {moved} outbox rows to Redis", flush=True)
            except Exception as e:
                print(f"[relay] error: {e}", flush=True)
                db.rollback()
            time.sleep(POLL_INTERVAL)
    finally:
        db.close()


if __name__ == "__main__":
    main()