import sys
import types
import pytest
import asyncio
from uuid import uuid4

# Provide a minimal fake `redis.asyncio` module to avoid requiring the redis package in tests
redis_mod = types.ModuleType("redis")
redis_asyncio = types.ModuleType("redis.asyncio")
setattr(redis_mod, "asyncio", redis_asyncio)
sys.modules["redis"] = redis_mod
sys.modules["redis.asyncio"] = redis_asyncio

import app.auth.tenant_resolver as tr
from domain.tenants import TenantUnauthorizedError


class FakeRedis:
    def __init__(self):
        self.store = {}
        self.sets = {}

    async def setex(self, key, ttl, value):
        self.store[key] = value

    async def set(self, key, value):
        self.store[key] = value

    async def get(self, key):
        return self.store.get(key)

    async def delete(self, key):
        return 1 if self.store.pop(key, None) is not None else 0

    async def sadd(self, key, member):
        self.sets.setdefault(key, set()).add(member)

    async def srem(self, key, member):
        s = self.sets.get(key)
        if s and member in s:
            s.remove(member)

    async def smembers(self, key):
        return set(self.sets.get(key, set()))


@pytest.mark.asyncio
async def test_add_and_resolve_tenant_api_key(monkeypatch):
    fake = FakeRedis()

    async def _get_client():
        return fake

    monkeypatch.setattr(tr, "get_redis_client", _get_client)

    tenant_id = uuid4()
    api_key = "s3cr3t"

    await tr.add_tenant_api_key_mapping(tenant_id=tenant_id, name="T", api_key=api_key)

    tenant = await tr.resolve_tenant_from_api_key(api_key)
    assert str(tenant.tenant_id) == str(tenant_id)


@pytest.mark.asyncio
async def test_invalid_api_key_raises(monkeypatch):
    fake = FakeRedis()

    async def _get_client():
        return fake

    monkeypatch.setattr(tr, "get_redis_client", _get_client)

    with pytest.raises(TenantUnauthorizedError):
        await tr.resolve_tenant_from_api_key("nope")
