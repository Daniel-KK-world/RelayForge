"""
Chaos test: send events, kill a worker container mid-flight, verify the
reaper requeues expired leases and all deliveries still settle.

Usage:
    python -m scripts.chaos_test --events 100
"""
import argparse
import asyncio
import subprocess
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
EVENT_TYPE = "chaos.test"
RECEIVER_URL = "http://host.docker.internal:9000/hook"


def ensure_endpoint():
    db = SessionLocal()
    try:
        row = db.execute(
            text("""
                SELECT e.id FROM endpoints e
                JOIN subscriptions s ON s.endpoint_id = e.id
                WHERE e.url = :url AND s.event_type_pattern = :et
                  AND e.status = 'active' AND s.active = true
                LIMIT 1
            """),
            {"url": RECEIVER_URL, "et": EVENT_TYPE},
        ).first()
    finally:
        db.close()
    if row:
        print(f"endpoint (reused): {row[0]}")
        return

    with httpx.Client(timeout=30.0) as client:
        r = client.post(
            f"{API}/api/v1/endpoints",
            headers={"Authorization": f"Bearer {API_KEY}"},
            json={"url": RECEIVER_URL, "event_types": [EVENT_TYPE]},
        )
        r.raise_for_status()
        print(f"endpoint (created): {r.json()['id']}")


async def send(count: int, run_id: str):
    sem = asyncio.Semaphore(20)
    async with httpx.AsyncClient(timeout=120.0) as client:
        async def one(i):
            async with sem:
                await client.post(
                    f"{API}/api/v1/events",
                    headers={
                        "Authorization": f"Bearer {API_KEY}",
                        "Idempotency-Key": f"chaos-{run_id}-{i}",
                    },
                    json={"type": EVENT_TYPE, "payload": {"n": i}},
                )
        await asyncio.gather(*[one(i) for i in range(count)])
    print(f"sent {count} chaos events")


def pending_count(run_id: str) -> int:
    db = SessionLocal()
    try:
        return db.execute(
            text("""
                SELECT count(*) FROM deliveries d
                JOIN events e ON e.id = d.event_id
                WHERE e.idempotency_key LIKE :prefix
                  AND d.status IN ('pending', 'in_progress')
            """),
            {"prefix": f"chaos-{run_id}-%"},
        ).scalar()
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=100)
    args = parser.parse_args()

    run_id = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    print(f"run_id = {run_id}")

    ensure_endpoint()
    asyncio.run(send(args.events, run_id))

    print("killing worker containers with SIGKILL...")
    t_kill = time.time()
    subprocess.run(["docker", "compose", "kill", "worker"], check=False)

    print("restarting workers...")
    subprocess.run(["docker", "compose", "start", "worker"], check=False)

    deadline = time.time() + 300
    last_log = 0
    while time.time() < deadline:
        remaining = pending_count(run_id)
        if remaining == 0:
            elapsed = time.time() - t_kill
            print(f"all deliveries settled in {elapsed:.1f}s after kill")
            break
        if time.time() - last_log >= 5:
            print(f"  pending/in_progress: {remaining}")
            last_log = time.time()
        time.sleep(1)
    else:
        print("TIMEOUT")

    db = SessionLocal()
    try:
        rows = db.execute(
            text("""
                SELECT d.status, count(*) FROM deliveries d
                JOIN events e ON e.id = d.event_id
                WHERE e.idempotency_key LIKE :prefix
                GROUP BY d.status
            """),
            {"prefix": f"chaos-{run_id}-%"},
        ).fetchall()
        print("final statuses:", {r[0]: r[1] for r in rows})
    finally:
        db.close()


if __name__ == "__main__":
    main()