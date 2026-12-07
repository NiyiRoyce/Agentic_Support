import pytest
from uuid import UUID
from domain.tenants import Tenant, TenantContext, hash_api_key


def test_tenant_model_and_context():
    key = "supersecretkey"
    hashed = hash_api_key(key)
    tenant = Tenant(name="Acme Corp", api_key_hash=hashed)

    assert isinstance(tenant.tenant_id, UUID)
    assert tenant.name == "Acme Corp"
    assert tenant.is_active

    ctx = TenantContext.from_tenant(tenant)
    assert ctx.name == tenant.name
    assert ctx.tenant_id == tenant.tenant_id


def test_verify_api_key_success_and_failure():
    key = "k1"
    hashed = hash_api_key(key)
    tenant = Tenant(name="T", api_key_hash=hashed)

    assert tenant.verify_api_key("k1") is True
    assert tenant.verify_api_key("wrong") is False


def test_hash_api_key_type_error():
    with pytest.raises(TypeError):
        hash_api_key(None)  # type: ignore
