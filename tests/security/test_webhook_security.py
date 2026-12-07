import sys
import types

# shim redis.asyncio to avoid external dependency in tests
redis_mod = types.ModuleType("redis")
redis_asyncio = types.ModuleType("redis.asyncio")
setattr(redis_mod, "asyncio", redis_asyncio)
sys.modules["redis"] = redis_mod
sys.modules["redis.asyncio"] = redis_asyncio

import pytest
import time
import hmac
import hashlib
from fastapi.testclient import TestClient

from app.main import app
from config.settings import settings


@pytest.fixture(autouse=True)
def set_secret():
    settings.webhook_shared_secret = "shh-secret"
    yield
    settings.webhook_shared_secret = None


def sign(payload: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def test_valid_signature_accepted():
    client = TestClient(app)
    body = b'{"event_type":"order.created","source":"shop","data":{"order_id":"1"}}'
    ts = str(int(time.time()))
    sig = sign(body, settings.webhook_shared_secret)

    resp = client.post(
        "/api/v1/webhooks",
        data=body,
        headers={
            "X-Webhook-Signature": sig,
            "X-Webhook-Timestamp": ts,
        },
    )

    assert resp.status_code == 200


def test_invalid_signature_rejected():
    client = TestClient(app)
    body = b'{"event_type":"order.created","source":"shop","data":{"order_id":"1"}}'
    ts = str(int(time.time()))
    resp = client.post(
        "/api/v1/webhooks",
        data=body,
        headers={
            "X-Webhook-Signature": "bad",
            "X-Webhook-Timestamp": ts,
        },
    )
    assert resp.status_code == 401


def test_stale_timestamp_rejected():
    client = TestClient(app)
    body = b'{"event_type":"order.created","source":"shop","data":{"order_id":"1"}}'
    ts = str(int(time.time()) - 10000)
    sig = sign(body, settings.webhook_shared_secret)

    resp = client.post(
        "/api/v1/webhooks",
        data=body,
        headers={
            "X-Webhook-Signature": sig,
            "X-Webhook-Timestamp": ts,
        },
    )
    assert resp.status_code == 400
