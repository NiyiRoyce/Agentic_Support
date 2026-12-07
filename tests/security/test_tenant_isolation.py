import pytest
from memory.store import InMemoryStore, SessionOwnershipError
from memory.manager import MemoryManager
from datetime import datetime


@pytest.mark.asyncio
async def test_tenant_cannot_read_other_tenant_session():
    store = InMemoryStore()
    manager = MemoryManager(store=store, llm_router=None, enable_summarization=False)

    # Tenant A creates a session
    tenant_a = "tenant_a"
    tenant_b = "tenant_b"

    session = await manager.create_session(user_id="user1", tenant_id=tenant_a)

    # Tenant B attempts to load Tenant A's session -> should raise
    with pytest.raises(SessionOwnershipError):
        await store.load_session(session.session_id, tenant_id=tenant_b)


@pytest.mark.asyncio
async def test_tenant_cannot_write_other_tenant_session():
    store = InMemoryStore()
    manager = MemoryManager(store=store, llm_router=None, enable_summarization=False)

    tenant_a = "tA"
    tenant_b = "tB"

    sess = await manager.create_session(user_id="u", tenant_id=tenant_b)

    # Tenant A tries to add message to tenant B's session via manager -> should raise
    with pytest.raises(SessionOwnershipError):
        await manager.add_message(
            session_id=sess.session_id,
            role="user",
            content="hello",
            tenant_id=tenant_a,
        )


@pytest.mark.asyncio
async def test_valid_tenant_can_crud_own_session():
    store = InMemoryStore()
    manager = MemoryManager(store=store, llm_router=None, enable_summarization=False)

    tenant = "tenant_ok"

    s = await manager.create_session(user_id="u1", tenant_id=tenant)
    assert s.tenant_id == tenant

    loaded = await manager.get_session(s.session_id, tenant_id=tenant)
    assert loaded is not None

    await manager.add_message(session_id=s.session_id, role="user", content="hi", tenant_id=tenant)

    await manager.update_session_metadata(s.session_id, {"k": "v"}, tenant_id=tenant)

    deleted = await manager.delete_session(s.session_id, tenant_id=tenant)
    assert deleted is True
