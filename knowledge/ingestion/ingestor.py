# document ingestion
"""Document ingestion service."""

from typing import List, Dict, Any, Optional
from pathlib import Path
from datetime import datetime
from hashlib import sha256

from knowledge.vector_store import Document
from knowledge.ingestion.chunking import TextChunker


class DocumentIngestor:
    """Service for ingesting documents into the knowledge base."""

    def __init__(self, chunker: Optional[TextChunker] = None):
        """Initialize ingestor."""
        self.chunker = chunker or TextChunker()

    def ingest_text_file(
        self,
        file_path: str,
        metadata: Optional[Dict[str, Any]] = None,
        *,
        tenant_id: str,
    ) -> List[Document]:
        """Ingest a text file."""
        tenant_metadata = self._tenant_metadata(metadata, tenant_id)
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()

            # Get file metadata
            file_info = Path(file_path)
            file_metadata = {
                "source": str(file_path),
                "filename": file_info.name,
                "file_size": file_info.stat().st_size,
                "ingested_at": datetime.utcnow().isoformat(),
            }
            file_metadata.update(tenant_metadata)

            # Chunk the content
            chunks = self.chunker.chunk_text(content)

            # Create documents
            documents = []
            for i, chunk in enumerate(chunks):
                doc_id = self._document_id(tenant_id, file_info.stem, i)
                doc = Document(
                    id=doc_id,
                    content=chunk,
                    metadata={
                        **file_metadata,
                        "chunk_index": i,
                        "total_chunks": len(chunks),
                    },
                )
                documents.append(doc)

            return documents

        except Exception as e:
            print(f"Error ingesting file {file_path}: {e}")
            return []

    def ingest_directory(
        self,
        directory_path: str,
        file_pattern: str = "*.txt",
        metadata: Optional[Dict[str, Any]] = None,
        *,
        tenant_id: str,
    ) -> List[Document]:
        """Ingest all files in a directory matching the pattern."""
        tenant_metadata = self._tenant_metadata(metadata, tenant_id)
        path = Path(directory_path)
        if not path.exists() or not path.is_dir():
            print(f"Directory {directory_path} does not exist")
            return []

        all_documents = []

        for file_path in path.glob(file_pattern):
            if file_path.is_file():
                docs = self.ingest_text_file(
                    str(file_path), tenant_metadata, tenant_id=tenant_id
                )
                all_documents.extend(docs)

        return all_documents

    def ingest_text_content(
        self,
        content: str,
        source_id: str,
        metadata: Optional[Dict[str, Any]] = None,
        *,
        tenant_id: str,
    ) -> List[Document]:
        """Ingest raw text content."""
        tenant_metadata = self._tenant_metadata(metadata, tenant_id)
        content_metadata = {
            "source": source_id,
            "ingested_at": datetime.utcnow().isoformat(),
        }
        content_metadata.update(tenant_metadata)

        # Chunk the content
        chunks = self.chunker.chunk_text(content)

        # Create documents
        documents = []
        for i, chunk in enumerate(chunks):
            doc_id = self._document_id(tenant_id, source_id, i)
            doc = Document(
                id=doc_id,
                content=chunk,
                metadata={
                    **content_metadata,
                    "chunk_index": i,
                    "total_chunks": len(chunks),
                },
            )
            documents.append(doc)

        return documents

    @staticmethod
    def _tenant_metadata(
        metadata: Optional[Dict[str, Any]],
        tenant_id: str,
    ) -> Dict[str, Any]:
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("tenant_id must not be empty")
        if metadata and metadata.get("tenant_id") not in (None, tenant_id):
            raise ValueError("metadata tenant_id must match the ingestion tenant")
        return {**(metadata or {}), "tenant_id": tenant_id}

    @staticmethod
    def _document_id(tenant_id: str, source_id: str, chunk_index: int) -> str:
        tenant_prefix = sha256(tenant_id.encode("utf-8")).hexdigest()[:16]
        return f"{tenant_prefix}_{source_id}_chunk_{chunk_index}"
