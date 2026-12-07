"""Webhook endpoints for external integrations.

Implements HMAC signature validation and replay protection.
"""

from fastapi import APIRouter, Depends, Request, HTTPException, status
import logging
import hmac
import hashlib
import time
from typing import Optional

from app.schemas.request import WebhookRequest
from app.schemas.response import WebhookResponse
from app.dependencies import verify_api_key
from config.settings import settings

router = APIRouter()
logger = logging.getLogger(__name__)


def validate_webhook_signature(payload: bytes, signature: str, secret: str) -> bool:
    """Validate HMAC-SHA256 signature using constant-time comparison.

    Accepts signatures with optional "sha256=" prefix.
    """
    if signature.startswith("sha256="):
        provided = signature.split("=", 1)[1]
    else:
        provided = signature

    computed = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, provided)


@router.post(
    "/webhooks",
    response_model=WebhookResponse,
    summary="Process webhook",
    description="Receive and process webhooks from external services",
)
async def process_webhook(
    request: Request,
) -> WebhookResponse:
    """
    Process incoming webhook.

    Args:
        request: Starlette Request (raw body is required for signature validation)

    Returns:
        WebhookResponse
    """
    # Extract raw body before any parsing
    raw = await request.body()

    # Validate required headers
    signature = request.headers.get("x-webhook-signature")
    timestamp = request.headers.get("x-webhook-timestamp")

    if not signature:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing webhook signature")

    if not timestamp:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing webhook timestamp")

    # Replay protection: timestamp must be within 300 seconds
    try:
        ts = int(timestamp)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid timestamp")

    now = int(time.time())
    if abs(now - ts) > 300:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Stale webhook timestamp")

    # Secret must be configured
    secret = settings.webhook_shared_secret
    if not secret:
        logger.error("Webhook secret not configured")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Webhook secret not configured")

    if not validate_webhook_signature(raw, signature, secret):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature")

    # Parse JSON into pydantic model after signature validated
    try:
        body_text = raw.decode("utf-8")
        payload = WebhookRequest.model_validate_json(body_text)
    except Exception as exc:
        logger.error("Failed to parse webhook payload", exc_info=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid webhook payload")

    logger.info(f"Received webhook: {payload.event_type} from {payload.source}")

    # Route webhook based on event type
    if payload.event_type.startswith("order."):
        return await _handle_order_webhook(payload)
    elif payload.event_type.startswith("ticket."):
        return await _handle_ticket_webhook(payload)
    else:
        logger.warning(f"Unknown webhook type: {payload.event_type}")

    return WebhookResponse(success=True, event_type=payload.event_type, message="Webhook processed")


async def _handle_order_webhook(request: WebhookRequest) -> WebhookResponse:
    """Handle order-related webhooks."""
    # Process order updates (e.g., from Shopify)
    # Update memory, notify users, etc.
    return WebhookResponse(
        success=True, event_type=request.event_type, message="Order webhook processed"
    )


async def _handle_ticket_webhook(request: WebhookRequest) -> WebhookResponse:
    """Handle ticket-related webhooks."""
    # Process ticket updates (e.g., from Gorgias)
    return WebhookResponse(
        success=True, event_type=request.event_type, message="Ticket webhook processed"
    )
