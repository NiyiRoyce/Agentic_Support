"""Pytest configuration for async tests."""

import sys
import types

import pytest

# Provide a minimal Redis module so unit tests can import the app without Redis.
redis_mod = types.ModuleType("redis")
redis_asyncio = types.ModuleType("redis.asyncio")
redis_exceptions = types.ModuleType("redis.exceptions")


class RedisError(Exception):
    pass


setattr(redis_mod, "asyncio", redis_asyncio)
setattr(redis_mod, "exceptions", redis_exceptions)
setattr(redis_exceptions, "RedisError", RedisError)
sys.modules["redis"] = redis_mod
sys.modules["redis.asyncio"] = redis_asyncio
sys.modules["redis.exceptions"] = redis_exceptions

# Ensure pytest-asyncio runs in auto mode for all tests
pytest_plugins = ("pytest_asyncio",)


@pytest.fixture(scope="session")
def anyio_backend():
    """Configure anyio backend."""
    return "asyncio"
