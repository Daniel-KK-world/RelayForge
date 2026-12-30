import secrets
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.deps import get_db, get_current_application
from app.models import Application, Endpoint, Subscription
from app.schemas import (
    EndpointCreate,
    EndpointResponse,
    SubscriptionCreate,
    SubscriptionResponse,
)
from app.services.url_safety import is_safe_url

router = APIRouter(prefix="/api/v1/endpoints", tags=["endpoints"])


@router.post("", response_model=EndpointResponse, status_code=status.HTTP_201_CREATED)
def create_endpoint(
    body: EndpointCreate,
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    # SSRF guard: reject obviously unsafe URLs at creation time
    safe, reason = is_safe_url(body.url)
    if not safe:
        raise HTTPException(
            status_code=400,
            detail=f"Endpoint URL rejected: {reason}",
        )

    secret = f"whsec_{secrets.token_hex(16)}"
    endpoint = Endpoint(
        id=uuid.uuid4(),
        application_id=app_row.id,
        url=body.url,
        description=body.description,
        status="active",
        secret_current=secret,
        timeout_ms=body.timeout_ms,
        max_attempts=body.max_attempts,
        backoff_base_s=body.backoff_base_s,
        backoff_cap_s=body.backoff_cap_s,
        max_concurrency=body.max_concurrency,
    )
    db.add(endpoint)
    db.flush()

    for pattern in body.event_types:
        db.add(
            Subscription(
                id=uuid.uuid4(),
                endpoint_id=endpoint.id,
                event_type_pattern=pattern,
                active=True,
            )
        )

    db.commit()
    db.refresh(endpoint)

    return EndpointResponse(
        id=endpoint.id,
        url=endpoint.url,
        description=endpoint.description,
        status=endpoint.status,
        secret=secret,  # returned once
        event_types=body.event_types,
        created_at=endpoint.created_at,
    )


@router.get("", response_model=list[EndpointResponse])
def list_endpoints(
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    endpoints = (
        db.query(Endpoint)
        .filter(Endpoint.application_id == app_row.id)
        .all()
    )
    result = []
    for ep in endpoints:
        patterns = [s.event_type_pattern for s in ep.subscriptions]
        result.append(
            EndpointResponse(
                id=ep.id,
                url=ep.url,
                description=ep.description,
                status=ep.status,
                secret=None,
                event_types=patterns,
                created_at=ep.created_at,
            )
        )
    return result


@router.delete("/{endpoint_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_endpoint(
    endpoint_id: uuid.UUID,
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    ep = (
        db.query(Endpoint)
        .filter(
            Endpoint.id == endpoint_id,
            Endpoint.application_id == app_row.id,
        )
        .first()
    )
    if not ep:
        raise HTTPException(status_code=404, detail="Endpoint not found")
    ep.status = "disabled"
    db.commit()


@router.post("/{endpoint_id}/subscriptions", response_model=SubscriptionResponse, status_code=201)
def add_subscription(
    endpoint_id: uuid.UUID,
    body: SubscriptionCreate,
    app_row: Application = Depends(get_current_application),
    db: Session = Depends(get_db),
):
    ep = (
        db.query(Endpoint)
        .filter(
            Endpoint.id == endpoint_id,
            Endpoint.application_id == app_row.id,
        )
        .first()
    )
    if not ep:
        raise HTTPException(status_code=404, detail="Endpoint not found")

    sub = Subscription(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        event_type_pattern=body.event_type_pattern,
        active=True,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return SubscriptionResponse(
        id=sub.id,
        endpoint_id=sub.endpoint_id,
        event_type_pattern=sub.event_type_pattern,
        active=sub.active,
    )