import uuid
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.models import Delivery, Endpoint, Outbox, Subscription


def fan_out_event(db: Session, event) -> int:
    """
    Find active subscriptions matching the event type, create Delivery + Outbox rows.
    Must be called inside the same transaction as the Event insert.
    Returns the number of deliveries created.
    """
    # For now: exact match on event_type_pattern.
    # Later: support glob like "payment.*"
    subs = (
        db.query(Subscription)
        .join(Endpoint)
        .filter(
            Endpoint.application_id == event.application_id,
            Endpoint.status == "active",
            Subscription.active == True,  # noqa: E712
            Subscription.event_type_pattern == event.event_type,
        )
        .all()
    )

    now = datetime.now(timezone.utc)
    count = 0
    for sub in subs:
        delivery_id = uuid.uuid4()
        delivery = Delivery(
            id=delivery_id,
            event_id=event.id,
            endpoint_id=sub.endpoint_id,
            subscription_id=sub.id,
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
        )
        db.add(delivery)
        db.add(
            Outbox(
                delivery_id=delivery_id,
                available_at=now,
                published_at=None,
            )
        )
        count += 1

    return count