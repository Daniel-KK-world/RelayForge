from fastapi import APIRouter, Depends, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest, CollectorRegistry, Gauge
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.deps import get_db
from app.services.redis_client import redis_client, READY_QUEUE

router = APIRouter(tags=["metrics"])

registry = CollectorRegistry()

deliveries_by_status = Gauge(
    "relayforge_deliveries_by_status",
    "Number of deliveries by status",
    ["status"],
    registry=registry,
)
attempts_by_outcome = Gauge(
    "relayforge_attempts_by_outcome",
    "Number of delivery attempts by outcome",
    ["error_class"],
    registry=registry,
)
ready_queue_depth = Gauge(
    "relayforge_ready_queue_depth",
    "Number of deliveries currently in Redis ready queue",
    registry=registry,
)
events_total = Gauge(
    "relayforge_events_total",
    "Total number of events ingested",
    registry=registry,
)


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)):
    # deliveries by status
    rows = db.execute(
        text("SELECT status, count(*) FROM deliveries GROUP BY status")
    ).fetchall()
    for status_value, count in rows:
        deliveries_by_status.labels(status=str(status_value)).set(count)

    # attempts by error_class
    rows = db.execute(
        text("SELECT coalesce(error_class, 'unknown'), count(*) FROM delivery_attempts GROUP BY 1")
    ).fetchall()
    for error_class, count in rows:
        attempts_by_outcome.labels(error_class=str(error_class)).set(count)

    # events total
    events_total.set(db.execute(text("SELECT count(*) FROM events")).scalar() or 0)

    # ready queue depth from Redis
    try:
        depth = redis_client.zcard(READY_QUEUE)
        ready_queue_depth.set(depth)
    except Exception:
        ready_queue_depth.set(-1)  # Redis unavailable

    return Response(content=generate_latest(registry), media_type=CONTENT_TYPE_LATEST)