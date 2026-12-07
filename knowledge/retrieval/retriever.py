"""Knowledge base retrieval service."""

from typing import List, Dict, Any, Optional

from knowledge.vector_store import VectorStore, Document
from knowledge.embeddings import Embedder


class KnowledgeRetriever:
    """Service for retrieving knowledge from vector store."""

    def __init__(
        self,
        vector_store: VectorStore,
        embedder: Embedder,
        max_results: int = 5,
        score_threshold: float = 0.7,
    ):
        self.vector_store = vector_store
        self.embedder = embedder
        self.max_results = max_results
        self.score_threshold = score_threshold

    async def retrieve(
        self,
        query: str,
        metadata_filter: Optional[Dict[str, Any]] = None,
        *,
        tenant_id: str,
    ) -> List[str]:
        """Retrieve relevant chunks within the authenticated tenant's knowledge base."""
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("tenant_id must not be empty")

        query_embedding = await self.embedder.embed_query(query)
        if not query_embedding:
            return []

        results = await self.vector_store.search(
            query_embedding=query_embedding,
            tenant_id=tenant_id,
            limit=self.max_results * 2,
            metadata_filter=metadata_filter,
        )

        filtered_results = [
            result
            for result in results
            if result.score is not None and result.score >= self.score_threshold
        ][: self.max_results]

        return [result.document.content for result in filtered_results]

    async def add_documents(self, documents: List[Document]) -> bool:
        """Add documents to the knowledge base."""
        for document in documents:
            tenant_id = document.metadata.get("tenant_id")
            if not isinstance(tenant_id, str) or not tenant_id.strip():
                raise ValueError("Every knowledge document must have a tenant_id")

        try:
            if not documents:
                return True

            docs_to_embed = [doc for doc in documents if doc.embedding is None]

            if docs_to_embed:
                texts = [doc.content for doc in docs_to_embed]
                embeddings = await self.embedder.embed_texts(texts)

                for doc, embedding in zip(docs_to_embed, embeddings):
                    doc.embedding = embedding

            return await self.vector_store.add_documents(documents)

        except Exception as e:
            print(f"Error adding documents: {e}")
            return False

    async def clear_knowledge_base(self, tenant_id: str) -> bool:
        """Clear only the specified tenant's knowledge base."""
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("tenant_id must not be empty")

        try:
            return await self.vector_store.clear(tenant_id=tenant_id)
        except Exception as e:
            print(f"Error clearing knowledge base: {e}")
            return False
