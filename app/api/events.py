import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.orm import Session
from app.deps import get_db, get_current_application
from app.models import Application, Event
from app.schemas import EventCreate, EventResponse

router = APIRouter(prefix="/api/v1/events", tags=["events"])


@router.post("", response_model=EventResponse)
def create_event(
    body: EventCreate,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(Event)
        .filter(
            Event.application_id == app_row.id,
            Event.idempotency_key == idempotency_key,
        )
        .first()
    )

    if existing:
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotent-Replay"] = "true"
        return EventResponse(
            id=existing.id,
            type=existing.event_type,
            status="accepted",
            idempotency_key=existing.idempotency_key,
            created_at=existing.created_at,
            delivery_count=0,
        )

    event = Event(
        id=uuid.uuid4(),
        application_id=app_row.id,
        event_type=body.type,
        payload=body.payload,
        idempotency_key=idempotency_key,
        ordering_key=body.ordering_key,
        created_at=datetime.now(timezone.utc),
    )
    db.add(event)
    db.commit()
    db.refresh(event)

    response.status_code = status.HTTP_202_ACCEPTED
    return EventResponse(
        id=event.id,
        type=event.event_type,
        status="accepted",
        idempotency_key=event.idempotency_key,
        created_at=event.created_at,
        delivery_count=0,
    )