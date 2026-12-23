from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field


class EventCreate(BaseModel):
    type: str = Field(..., min_length=1, max_length=200)
    payload: dict
    ordering_key: str | None = None


class EventResponse(BaseModel):
    id: UUID
    type: str
    status: str
    idempotency_key: str
    created_at: datetime
    delivery_count: int