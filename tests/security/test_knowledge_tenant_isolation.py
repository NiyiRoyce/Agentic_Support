"""Tests for tenant-scoped knowledge retrieval and ingestion."""

import tempfile
from types import SimpleNamespace

import pytest

from knowledge.ingestion import DocumentIngestor
from knowledge.retrieval import KnowledgeRetriever
from knowledge.vector_store.base import Document, SearchResult
from knowledge.vector_store import ChromaVectorStore
from orchestration.context import OrchestrationContext
from orchestration.router import OrchestrationRouter


class FakeEmbedder:
    def __init__(self, embedding=None):
        self.embedding = [0.1, 0.2] if embedding is None else embedding

    async def embed_query(self, query):
        return self.embedding

    async def embed_texts(self, texts):
        return [[0.1, 0.2] for _ in texts]


class TenantVectorStore:
    def __init__(self):
        self.searched_tenant = None
        self.all_documents_requested = False
        self.documents = {
            "tenant-a": Document(
                id="a", content="Tenant A policy", metadata={"tenant_id": "tenant-a"}
            ),
            "tenant-b": Document(
                id="b", content="Tenant B policy", metadata={"tenant_id": "tenant-b"}
            ),
        }

    async def search(self, query_embedding, tenant_id, limit=10, metadata_filter=None):
        self.searched_tenant = tenant_id
        document = self.documents.get(tenant_id)
        if document is None:
            return []
        return [SearchResult(document=document, score=0.9)]

    async def get_all_documents(self, tenant_id):
        self.all_documents_requested = True
        return list(self.documents.values())

    async def add_documents(self, documents):
        return True


@pytest.mark.asyncio
async def test_retrieval_is_filtered_to_authenticated_tenant():
    store = TenantVectorStore()
    retriever = KnowledgeRetriever(store, FakeEmbedder(), score_threshold=0.5)

    results = await retriever.retrieve("policy", tenant_id="tenant-a")

    assert results == ["Tenant A policy"]
    assert store.searched_tenant == "tenant-a"
    assert not store.all_documents_requested


@pytest.mark.asyncio
async def test_empty_or_unavailable_results_never_fall_back_to_all_documents():
    store = TenantVectorStore()
    retriever = KnowledgeRetriever(store, FakeEmbedder(), score_threshold=1.0)

    results = await retriever.retrieve("policy", tenant_id="tenant-a")

    assert results == []
    assert not store.all_documents_requested

    no_embedding = KnowledgeRetriever(store, FakeEmbedder(embedding=[]))
    assert await no_embedding.retrieve("policy", tenant_id="tenant-a") == []
    assert not store.all_documents_requested


def test_ingestion_tags_tenant_and_namespaces_document_ids():
    ingestor = DocumentIngestor()

    tenant_a = ingestor.ingest_text_content(
        "Tenant-specific policy", "policy", tenant_id="tenant-a"
    )[0]
    tenant_b = ingestor.ingest_text_content(
        "Tenant-specific policy", "policy", tenant_id="tenant-b"
    )[0]

    assert tenant_a.metadata["tenant_id"] == "tenant-a"
    assert tenant_b.metadata["tenant_id"] == "tenant-b"
    assert tenant_a.id != tenant_b.id


@pytest.mark.asyncio
async def test_untagged_documents_are_rejected():
    retriever = KnowledgeRetriever(TenantVectorStore(), FakeEmbedder())

    with pytest.raises(ValueError, match="tenant_id"):
        await retriever.add_documents(
            [Document(id="untagged", content="private", metadata={})]
        )


@pytest.mark.asyncio
async def test_chroma_search_and_clear_are_tenant_scoped():
    with tempfile.TemporaryDirectory() as directory:
        store = ChromaVectorStore(persist_directory=directory)
        retriever = KnowledgeRetriever(store, FakeEmbedder(), score_threshold=0.0)
        await retriever.add_documents(
            [
                Document(
                    id="same-source",
                    content="Tenant A policy",
                    metadata={"tenant_id": "tenant-a"},
                ),
                Document(
                    id="same-source",
                    content="Tenant B policy",
                    metadata={"tenant_id": "tenant-b"},
                ),
            ]
        )

        assert await retriever.retrieve("policy", tenant_id="tenant-a") == [
            "Tenant A policy"
        ]
        assert await retriever.clear_knowledge_base(tenant_id="tenant-a")
        assert await store.count() == 1


@pytest.mark.asyncio
async def test_orchestration_passes_authenticated_tenant_to_retrieval():
    class TrackingRetriever:
        tenant_id = None

        async def retrieve(self, query, *, tenant_id):
            self.tenant_id = tenant_id
            return ["tenant content"]

    router = object.__new__(OrchestrationRouter)
    router.knowledge_retriever = TrackingRetriever()
    context = OrchestrationContext(
        user_message="question",
        tenant_id="tenant-a",
    )
    action = SimpleNamespace(component="knowledge_base", parameters={})

    result = await router._execute_data_fetch(context, action)

    assert router.knowledge_retriever.tenant_id == "tenant-a"
    assert result == {"success": True, "data": {"chunks": ["tenant content"]}}
