from __future__ import annotations

import structlog
from datetime import datetime
from typing import Optional
from uuid import UUID

import redis.asyncio as redis

from config.settings import settings
from domain.tenants import (
    Tenant,
    TenantNotFoundError,
    TenantUnauthorizedError,
    hash_api_key as domain_hash_api_key,
)

logger = structlog.get_logger(__name__)

_redis_client: Optional[redis.Redis] = None


def hash_api_key(api_key: str) -> str:
    """Hash an API key using SHA256 (wrapper to domain helper)."""
    return domain_hash_api_key(api_key)


async def get_redis_client() -> redis.Redis:
    """Get or create the shared Redis client."""
    global _redis_client
    if _redis_client is None:
        if not settings.redis_url:
            raise RuntimeError("Redis URL must be configured for tenant resolver")
        _redis_client = redis.Redis.from_url(
            settings.redis_url,
            decode_responses=True,
        )
    return _redis_client


async def add_tenant_api_key_mapping(
    tenant_id: UUID,
    name: str,
    api_key: str,
) -> None:
    """Store a tenant API key mapping in Redis."""
    client = await get_redis_client()
    api_key_hash = hash_api_key(api_key)
    # Store mapping with TTL
    await client.setex(
        f"tenant:apikey:{api_key_hash}", settings.tenant_api_key_ttl, str(tenant_id)
    )

    tenant = Tenant(
        tenant_id=tenant_id,
        name=name,
        created_at=datetime.utcnow(),
        is_active=True,
        api_key_hash=api_key_hash,
    )
    # persist tenant record
    await client.setex(
        f"tenant:{tenant_id}", settings.tenant_api_key_ttl, tenant.model_dump_json()
    )
    logger.info("tenant_api_key_mapping_added", tenant_id=str(tenant_id))


async def resolve_tenant_from_api_key(api_key: str) -> Tenant:
    """Resolve the tenant that owns the provided API key."""
    if settings.is_development and settings.api_key and api_key == settings.api_key:
        return Tenant(
            tenant_id=UUID(int=0),
            name="development",
            created_at=datetime.utcnow(),
            is_active=True,
            api_key_hash=hash_api_key(api_key),
        )

    client = await get_redis_client()
    api_key_hash = hash_api_key(api_key)
    tenant_id = await client.get(f"tenant:apikey:{api_key_hash}")
    if not tenant_id:
        logger.warning("tenant_resolve_failed", reason="no_mapping")
        raise TenantUnauthorizedError("Invalid API key")

    tenant_payload = await client.get(f"tenant:{tenant_id}")
    if not tenant_payload:
        logger.warning(
            "tenant_resolve_failed", reason="missing_payload", tenant_id=tenant_id
        )
        raise TenantNotFoundError("Tenant record missing")

    try:
        tenant = Tenant.model_validate_json(tenant_payload)
    except Exception as exc:
        logger.error("tenant_record_invalid", tenant_id=tenant_id, error=str(exc))
        raise TenantUnauthorizedError("Tenant record invalid") from exc

    # Verify provided API key matches stored tenant hash using constant-time compare
    if not tenant.verify_api_key(api_key):
        logger.warning(
            "tenant_resolve_failed",
            reason="hash_mismatch",
            tenant_id=str(tenant.tenant_id),
        )
        raise TenantUnauthorizedError("Invalid API key")

    return tenant
