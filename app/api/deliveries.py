import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.deps import get_db, get_current_application
from app.models import Application, Delivery, DeliveryAttempt, Endpoint, Outbox

router = APIRouter(prefix="/api/v1", tags=["deliveries"])


def _get_owned_delivery(db, delivery_id, app_row):
    return (
        db.query(Delivery)
        .join(Endpoint, Endpoint.id == Delivery.endpoint_id)
        .filter(Delivery.id == delivery_id, Endpoint.application_id == app_row.id)
        .first()
    )


@router.get("/deliveries/{delivery_id}")
def get_delivery(
    delivery_id: uuid.UUID,
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    row = _get_owned_delivery(db, delivery_id, app_row)
    if not row:
        raise HTTPException(status_code=404, detail="Delivery not found")
    return {
        "id": str(row.id),
        "event_id": str(row.event_id),
        "endpoint_id": str(row.endpoint_id),
        "status": row.status,
        "attempt_count": row.attempt_count,
        "next_attempt_at": row.next_attempt_at,
        "last_status_code": row.last_status_code,
        "last_error_class": row.last_error_class,
        "completed_at": row.completed_at,
    }


@router.get("/deliveries/{delivery_id}/attempts")
def list_attempts(
    delivery_id: uuid.UUID,
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    delivery = _get_owned_delivery(db, delivery_id, app_row)
    if not delivery:
        raise HTTPException(status_code=404, detail="Delivery not found")

    attempts = (
        db.query(DeliveryAttempt)
        .filter(DeliveryAttempt.delivery_id == delivery_id)
        .order_by(DeliveryAttempt.attempt_number)
        .all()
    )
    return {
        "data": [
            {
                "attempt_number": a.attempt_number,
                "started_at": a.started_at,
                "duration_ms": a.duration_ms,
                "response_status": a.response_status,
                "error_class": a.error_class,
                "response_body_snippet": a.response_body_snippet,
            }
            for a in attempts
        ]
    }


@router.post("/dead-letters/{delivery_id}/replay")
def replay_dead_letter(
    delivery_id: uuid.UUID,
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    delivery = _get_owned_delivery(db, delivery_id, app_row)
    if not delivery:
        raise HTTPException(status_code=404, detail="Delivery not found")
    if delivery.status != "dead_letter":
        raise HTTPException(status_code=400, detail="Delivery is not in dead_letter")

    now = datetime.now(timezone.utc)
    delivery.status = "pending"
    delivery.next_attempt_at = now
    delivery.leased_by = None
    delivery.lease_expires_at = None
    delivery.completed_at = None
    delivery.last_error_class = None
    delivery.last_status_code = None
    # NOTE: do NOT reset attempt_count. Keeps attempt numbers unique.

    existing_outbox = (
        db.query(Outbox).filter(Outbox.delivery_id == delivery.id).first()
    )
    if existing_outbox:
        existing_outbox.published_at = None
        existing_outbox.available_at = now
    else:
        db.add(Outbox(delivery_id=delivery.id, available_at=now, published_at=None))

    db.commit()

    return {
        "id": str(delivery.id),
        "status": "pending",
        "message": "replayed",
        "attempt_count": delivery.attempt_count,
    }