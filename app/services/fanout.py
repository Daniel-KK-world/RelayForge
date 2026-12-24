import uuid
from datetime import datetime, timezone
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.models import Delivery, Outbox


def fan_out_event(db: Session, event) -> int:
    """
    Find active subscriptions matching the event type, create Delivery + Outbox rows.
    Must be called inside the same transaction as the Event insert.
    Returns the number of deliveries created.
    """
    subs = db.execute(
        text("""
            SELECT s.id AS subscription_id, s.endpoint_id
            FROM subscriptions s
            JOIN endpoints e ON e.id = s.endpoint_id
            WHERE e.application_id = :app_id
              AND e.status = 'active'
              AND s.active = true
              AND s.event_type_pattern = :event_type
        """),
        {
            "app_id": str(event.application_id),
            "event_type": event.event_type,
        },
    ).fetchall()

    now = datetime.now(timezone.utc)
    count = 0
    for sub in subs:
        delivery_id = uuid.uuid4()
        db.add(
            Delivery(
                id=delivery_id,
                event_id=event.id,
                endpoint_id=sub.endpoint_id,
                subscription_id=sub.subscription_id,
                status="pending",
                attempt_count=0,
                next_attempt_at=now,
            )
        )
        db.add(
            Outbox(
                delivery_id=delivery_id,
                available_at=now,
                published_at=None,
            )
        )
        count += 1

    return count