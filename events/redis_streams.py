"""Durable Redis Streams ingress for external webhook events."""

import hashlib
import json
from typing import Any, Dict, Optional, Tuple

from config.settings import settings
from redis.exceptions import RedisError

WEBHOOK_STREAM_KEY = "support:webhooks"


class WebhookQueueError(RuntimeError):
    """Raised when an event cannot be durably written to Redis Streams."""


async def _get_redis_client():
    from app.auth.tenant_resolver import get_redis_client

    try:
        return await get_redis_client()
    except RuntimeError as exc:
        raise WebhookQueueError(
            "Redis is not configured for webhook ingestion"
        ) from exc


_ENQUEUE_SCRIPT = """
local previous_id = redis.call("GET", KEYS[1])
if previous_id then
    return {0, previous_id}
end

local stream_id = redis.call(
    "XADD", KEYS[2], "*",
    "event_id", ARGV[1],
    "source", ARGV[2],
    "event_type", ARGV[3],
    "payload", ARGV[4]
)
redis.call("SET", KEYS[1], stream_id, "EX", ARGV[5])
return {1, stream_id}
"""


async def enqueue_webhook(
    event_id: str,
    source: Optional[str],
    event_type: str,
    payload: Dict[str, Any],
) -> Tuple[bool, str]:
    """Atomically deduplicate and persist a signed webhook event."""
    source = source or "unspecified"
    dedupe_digest = hashlib.sha256(f"{source}:{event_id}".encode("utf-8")).hexdigest()
    idempotency_key = f"support:webhook:idempotency:{dedupe_digest}"
    serialized_event = json.dumps(payload)

    try:
        client = await _get_redis_client()
        result = await client.eval(
            _ENQUEUE_SCRIPT,
            2,
            idempotency_key,
            WEBHOOK_STREAM_KEY,
            event_id,
            source,
            event_type,
            serialized_event,
            settings.webhook_idempotency_ttl_seconds,
        )
    except RedisError as exc:
        raise WebhookQueueError("Unable to persist webhook event to Redis") from exc
    enqueued, stream_id = result
    if isinstance(stream_id, bytes):
        stream_id = stream_id.decode("utf-8")
    return bool(enqueued), str(stream_id)
