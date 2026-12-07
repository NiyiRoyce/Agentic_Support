"""Webhook ingress for external integrations."""

import hashlib
import hmac
import logging
import time

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import ValidationError

from app.schemas.request import WebhookRequest
from app.schemas.response import WebhookResponse
from config.settings import settings
from events.redis_streams import WebhookQueueError, enqueue_webhook

router = APIRouter()
logger = logging.getLogger(__name__)


def validate_webhook_signature(payload: bytes, signature: str, secret: str) -> bool:
    """Validate a hex-encoded HMAC-SHA256 signature."""
    provided = signature.removeprefix("sha256=")
    computed = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, provided)


@router.post(
    "/webhooks",
    response_model=WebhookResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Accept webhook",
    description="Validate and persist a webhook for downstream processing",
)
async def process_webhook(request: Request) -> WebhookResponse:
    """Validate and durably enqueue an incoming webhook."""
    raw = await request.body()
    signature = request.headers.get("x-webhook-signature")
    timestamp = request.headers.get("x-webhook-timestamp")

    if not signature:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing webhook signature",
        )
    if not timestamp:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing webhook timestamp",
        )

    try:
        timestamp_seconds = int(timestamp)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid timestamp",
        ) from exc

    if abs(int(time.time()) - timestamp_seconds) > 300:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stale webhook timestamp",
        )

    secret = settings.webhook_shared_secret
    if not secret:
        logger.error("Webhook secret not configured")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Webhook secret not configured",
        )

    if not validate_webhook_signature(raw, signature, secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid webhook signature",
        )

    try:
        payload = WebhookRequest.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook payload",
        ) from exc

    try:
        enqueued, stream_id = await enqueue_webhook(
            event_id=payload.event_id,
            source=payload.source,
            event_type=payload.event_type,
            payload=payload.model_dump(mode="json"),
        )
    except WebhookQueueError as exc:
        logger.exception("Failed to persist webhook event")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook queue unavailable; retry delivery",
            headers={"Retry-After": "5"},
        ) from exc
    logger.info(
        "Webhook accepted for downstream processing",
        extra={
            "event_id": payload.event_id,
            "event_type": payload.event_type,
            "source": payload.source,
            "duplicate": not enqueued,
            "stream_id": stream_id,
        },
    )
    return WebhookResponse(
        success=True,
        event_type=payload.event_type,
        event_id=payload.event_id,
        stream_id=stream_id,
        duplicate=not enqueued,
        message="Webhook accepted for downstream processing",
    )
