import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    String,
    Integer,
    Boolean,
    DateTime,
    JSON,
    Enum as SAEnum,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Application(Base):
    __tablename__ = "applications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    api_key_prefix = Column(String, nullable=False)
    api_key_hash = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    endpoints = relationship("Endpoint", back_populates="application")
    events = relationship("Event", back_populates="application")


class Endpoint(Base):
    __tablename__ = "endpoints"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(
        UUID(as_uuid=True), ForeignKey("applications.id"), nullable=False
    )
    url = Column(String, nullable=False)
    description = Column(String, nullable=True)
    status = Column(
        SAEnum("active", "disabled", name="endpoint_status"),
        nullable=False,
        default="active",
    )
    secret_current = Column(String, nullable=False)  # whsec_...
    secret_previous = Column(String, nullable=True)
    timeout_ms = Column(Integer, nullable=False, default=10000)
    max_attempts = Column(Integer, nullable=False, default=8)
    backoff_base_s = Column(Integer, nullable=False, default=30)
    backoff_cap_s = Column(Integer, nullable=False, default=21600)
    max_concurrency = Column(Integer, nullable=False, default=200)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    application = relationship("Application", back_populates="endpoints")
    subscriptions = relationship("Subscription", back_populates="endpoint")
    deliveries = relationship("Delivery", back_populates="endpoint")

    __table_args__ = (
        Index("ix_endpoints_application_id", "application_id"),
        Index("ix_endpoints_status", "status"),
    )


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    endpoint_id = Column(
        UUID(as_uuid=True), ForeignKey("endpoints.id"), nullable=False
    )
    event_type_pattern = Column(String, nullable=False)
    active = Column(Boolean, nullable=False, default=True)

    endpoint = relationship("Endpoint", back_populates="subscriptions")
    deliveries = relationship("Delivery", back_populates="subscription")

    __table_args__ = (
        UniqueConstraint(
            "endpoint_id", "event_type_pattern", name="uq_subscription_endpoint_pattern"
        ),
    )


class Event(Base):
    __tablename__ = "events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(
        UUID(as_uuid=True), ForeignKey("applications.id"), nullable=False
    )
    event_type = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)
    idempotency_key = Column(String, nullable=False)
    ordering_key = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    application = relationship("Application", back_populates="events")
    deliveries = relationship("Delivery", back_populates="event")

    __table_args__ = (
        UniqueConstraint(
            "application_id", "idempotency_key", name="uq_event_app_idempotency"
        ),
        Index("ix_events_event_type", "event_type"),
        Index("ix_events_created_at", "created_at"),
    )


class Delivery(Base):
    __tablename__ = "deliveries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id = Column(UUID(as_uuid=True), ForeignKey("events.id"), nullable=False)
    endpoint_id = Column(
        UUID(as_uuid=True), ForeignKey("endpoints.id"), nullable=False
    )
    subscription_id = Column(
        UUID(as_uuid=True), ForeignKey("subscriptions.id"), nullable=False
    )
    status = Column(
        SAEnum(
            "pending",
            "in_progress",
            "succeeded",
            "dead_letter",
            "cancelled",
            name="delivery_status",
        ),
        nullable=False,
        default="pending",
    )
    attempt_count = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    leased_by = Column(String, nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    last_error_class = Column(String, nullable=True)
    last_status_code = Column(Integer, nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    event = relationship("Event", back_populates="deliveries")
    endpoint = relationship("Endpoint", back_populates="deliveries")
    subscription = relationship("Subscription", back_populates="deliveries")
    attempts = relationship("DeliveryAttempt", back_populates="delivery")
    outbox = relationship("Outbox", back_populates="delivery", uselist=False)

    __table_args__ = (
        UniqueConstraint("event_id", "endpoint_id", name="uq_delivery_event_endpoint"),
        Index("ix_deliveries_status_next_attempt", "status", "next_attempt_at"),
        Index("ix_deliveries_lease_expires_at", "lease_expires_at"),
    )


class DeliveryAttempt(Base):
    __tablename__ = "delivery_attempts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    delivery_id = Column(
        UUID(as_uuid=True), ForeignKey("deliveries.id"), nullable=False
    )
    attempt_number = Column(Integer, nullable=False)
    worker_id = Column(String, nullable=False)
    request_headers = Column(JSON, nullable=False)
    response_status = Column(Integer, nullable=True)
    response_body_snippet = Column(String, nullable=True)
    duration_ms = Column(Integer, nullable=False)
    error_class = Column(String, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=False)

    delivery = relationship("Delivery", back_populates="attempts")

    __table_args__ = (
        UniqueConstraint(
            "delivery_id", "attempt_number", name="uq_attempt_delivery_number"
        ),
    )


class Outbox(Base):
    __tablename__ = "outbox"

    id = Column(Integer, primary_key=True, autoincrement=True)
    delivery_id = Column(
        UUID(as_uuid=True), ForeignKey("deliveries.id"), nullable=False, unique=True
    )
    available_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    published_at = Column(DateTime(timezone=True), nullable=True)

    delivery = relationship("Delivery", back_populates="outbox")

    __table_args__ = (
        Index("ix_outbox_published_id", "published_at", "id"),
    )