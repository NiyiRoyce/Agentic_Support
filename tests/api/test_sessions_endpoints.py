from fastapi.testclient import TestClient
import pytest

from app.main import app
from domain.tenants import Tenant, hash_api_key
from uuid import uuid4
from app.dependencies import get_memory_manager, verify_api_key
from memory.manager import MemoryManager
from memory.store import InMemoryStore
from config.settings import settings


def make_tenant(name: str):
    # create a Tenant with a UUID tenant_id
    return Tenant(name=name, api_key_hash=hash_api_key("k"), tenant_id=uuid4())  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def override_memory_manager():
    # Provide isolated in-memory store per test
    mm = MemoryManager(
        store=InMemoryStore(), llm_router=None, enable_summarization=False
    )

    def _get_mm():
        return mm

    app.dependency_overrides[get_memory_manager] = _get_mm
    yield
    app.dependency_overrides.pop(get_memory_manager, None)


def test_missing_api_key_returns_401():
    # Override verify_api_key to raise 401
    def _raise_401():
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="API key missing")

    app.dependency_overrides[verify_api_key] = _raise_401
    client = TestClient(app)

    resp = client.post("/api/v1/sessions", json={"user_id": "u1"})
    assert resp.status_code == 401

    app.dependency_overrides.pop(verify_api_key, None)


def test_tenant_cannot_access_other_tenant_session():
    tenant_a = make_tenant("A")
    tenant_b = make_tenant("B")

    # create session as tenant A
    app.dependency_overrides[verify_api_key] = lambda: tenant_a
    # ensure middleware accepts any header by patching resolver
    from app.middleware import tenant_context

    async def _resolve_a(api_key):
        return tenant_a

    tenant_context.resolve_tenant_from_api_key = _resolve_a
    client = TestClient(app)
    resp = client.post(
        "/api/v1/sessions", json={"user_id": "u1"}, headers={"X-API-Key": "x"}
    )
    assert resp.status_code == 201
    session_id = resp.json()["session_id"]

    # attempt to read as tenant B -> 403
    app.dependency_overrides[verify_api_key] = lambda: tenant_b

    async def _resolve_b(api_key):
        return tenant_b

    tenant_context.resolve_tenant_from_api_key = _resolve_b
    resp2 = client.get(f"/api/v1/sessions/{session_id}", headers={"X-API-Key": "x"})
    assert resp2.status_code == 403
    history = client.get(
        f"/api/v1/sessions/{session_id}/history", headers={"X-API-Key": "x"}
    )
    assert history.status_code == 403
    update = client.patch(
        f"/api/v1/sessions/{session_id}",
        json={"metadata": {"attempt": "cross-tenant"}},
        headers={"X-API-Key": "x"},
    )
    assert update.status_code == 403

    app.dependency_overrides.pop(verify_api_key, None)


def test_tenant_can_crud_own_session():
    tenant = make_tenant("Owner")
    app.dependency_overrides[verify_api_key] = lambda: tenant
    from app.middleware import tenant_context

    async def _resolve_owner(api_key):
        return tenant

    tenant_context.resolve_tenant_from_api_key = _resolve_owner
    client = TestClient(app)

    # Create
    resp = client.post(
        "/api/v1/sessions", json={"user_id": "u_x"}, headers={"X-API-Key": "x"}
    )
    assert resp.status_code == 201
    sid = resp.json()["session_id"]

    # Get
    resp = client.get(f"/api/v1/sessions/{sid}", headers={"X-API-Key": "x"})
    assert resp.status_code == 200

    # Update metadata
    resp = client.patch(
        f"/api/v1/sessions/{sid}",
        json={"metadata": {"k": "v"}, "merge": True},
        headers={"X-API-Key": "x"},
    )
    assert resp.status_code == 200
    assert resp.json()["metadata"]["k"] == "v"

    # Delete
    resp = client.delete(f"/api/v1/sessions/{sid}", headers={"X-API-Key": "x"})
    assert resp.status_code == 204

    app.dependency_overrides.pop(verify_api_key, None)


@pytest.mark.asyncio
async def test_development_api_key_returns_tenant(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "api_key", "development-key")

    tenant = await verify_api_key("development-key")

    assert isinstance(tenant, Tenant)
    assert tenant.name == "development"
