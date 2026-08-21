"""Offline guideline ingestion and request-time retrieval orchestration."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..db.database import get_session
from .embedder import Embedder
from .ingestor import extract_guideline_chunks
from .vector_store import GuidelineVectorStore


class RAGService:
    def __init__(self, db: Session, embedder: Embedder | None = None, vector_store: GuidelineVectorStore | None = None):
        self.db = db
        self._embedder = embedder or Embedder()
        self._vector_store = vector_store or GuidelineVectorStore(db)

    def ingest(
        self, pdf_path: str, *, version: str, title: str | None = None,
        force: bool = False, metadata: dict | None = None,
    ) -> int:
        """Extract, embed, and store one versioned PDF. Caller owns commit."""
        path = Path(pdf_path)
        version = version.strip()
        if not version:
            raise ValueError("A non-empty guideline version is required")
        existing = self._vector_store.find_document(path.name, version)
        if existing and not force:
            return 0
        if existing:
            self._vector_store.delete_document(existing)

        chunks, page_count = extract_guideline_chunks(path)
        if not chunks:
            raise ValueError(f"No extractable text found in guideline PDF: {path}")
        embeddings = self._embedder.embed_documents([chunk.content for chunk in chunks])
        document = self._vector_store.add_document(
            title=title or path.stem,
            source_file=path.name,
            version=version,
            file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            page_count=page_count,
            metadata=metadata,
        )
        return self._vector_store.add_chunks(document, chunks, embeddings)

    def retrieve(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        query = query.strip()
        if not query:
            raise ValueError("Guideline retrieval query cannot be empty")
        return self._vector_store.similarity_search(self._embedder.embed_query(query), top_k=top_k)

    @staticmethod
    def build_context(results: list[dict[str, Any]], max_chars: int = 6000) -> str:
        sections: list[str] = []
        used = 0
        for item in results:
            header = (
                f"[Guideline: {item['title']}; version {item['guideline_version']}; "
                f"page {item['page_number']}; section: {item.get('section') or 'unspecified'}]"
            )
            block = f"{header}\n{item['content']}"
            remaining = max_chars - used
            if remaining <= 0:
                break
            sections.append(block[:remaining])
            used += len(block)
        return "\n\n---\n\n".join(sections)

    def list_sources(self) -> list[dict[str, Any]]:
        return self._vector_store.list_sources()


def retrieve_guidelines(
    query: str, top_k: int = 5, *, db: Session | None = None,
    embedder: Embedder | None = None,
) -> list[dict[str, Any]]:
    """Embed a complaint and return its top guideline chunks with provenance."""
    owns_session = db is None
    session = db or get_session()
    try:
        return RAGService(session, embedder=embedder).retrieve(query, top_k=top_k)
    finally:
        if owns_session:
            session.close()
