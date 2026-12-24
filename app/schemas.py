from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field
from typing import List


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
    
class EndpointCreate(BaseModel):
    url: str = Field(..., min_length=1)
    description: str | None = None
    event_types: List[str] = Field(..., min_length=1)
    timeout_ms: int = 10000
    max_attempts: int = 8
    backoff_base_s: int = 30
    backoff_cap_s: int = 21600
    max_concurrency: int = 200


class EndpointResponse(BaseModel):
    id: UUID
    url: str
    description: str | None
    status: str
    secret: str | None = None  # only returned on creation
    event_types: List[str]
    created_at: datetime


class SubscriptionCreate(BaseModel):
    event_type_pattern: str = Field(..., min_length=1)


class SubscriptionResponse(BaseModel):
    id: UUID
    endpoint_id: UUID
    event_type_pattern: str
    active: bool