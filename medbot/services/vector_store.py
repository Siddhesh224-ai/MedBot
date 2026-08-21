"""PostgreSQL/pgvector persistence for versioned clinical guidelines."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..db.models import GuidelineChunk, GuidelineDocument


class GuidelineVectorStore:
    def __init__(self, db: Session):
        self.db = db

    def find_document(self, source_file: str, version: str) -> GuidelineDocument | None:
        return self.db.scalars(select(GuidelineDocument).where(
            GuidelineDocument.source_file == source_file,
            GuidelineDocument.version == version,
        )).first()

    def delete_document(self, document: GuidelineDocument) -> None:
        self.db.delete(document)
        self.db.flush()

    def add_document(
        self, *, title: str, source_file: str, version: str,
        file_sha256: str, page_count: int, metadata: dict | None = None,
    ) -> GuidelineDocument:
        document = GuidelineDocument(
            title=title, source_file=source_file, version=version,
            file_sha256=file_sha256, page_count=page_count,
            metadata_json=metadata or {},
        )
        self.db.add(document)
        self.db.flush()
        return document

    def add_chunks(self, document: GuidelineDocument, chunks: list, embeddings: list[list[float]]) -> int:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must have the same length")
        for chunk, embedding in zip(chunks, embeddings):
            self.db.add(GuidelineChunk(
                document_id=document.id,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                section=chunk.section,
                content=chunk.content,
                embedding=embedding,
                metadata_json={"page_number": chunk.page_number, "section": chunk.section},
            ))
        self.db.flush()
        return len(chunks)

    def similarity_search(self, query_embedding: list[float], top_k: int = 5) -> list[dict[str, Any]]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        # The IVFFlat index is created with 100 lists.  Its default of one probe can
        # return no rows at all for a newly ingested, small guideline corpus. Search
        # every list so retrieval remains complete as the corpus grows; SET LOCAL is
        # scoped to this transaction and does not alter the database globally.
        self.db.execute(text("SET LOCAL ivfflat.probes = 100"))
        distance = GuidelineChunk.embedding.cosine_distance(query_embedding)
        stmt = (
            select(GuidelineChunk, GuidelineDocument, distance.label("distance"))
            .join(GuidelineDocument, GuidelineChunk.document_id == GuidelineDocument.id)
            .order_by(distance)
            .limit(top_k)
        )
        return [
            {
                "id": chunk.id,
                "content": chunk.content,
                "page_content": chunk.content,
                "page_number": chunk.page_number,
                "section": chunk.section,
                "chunk_index": chunk.chunk_index,
                "document_id": document.id,
                "title": document.title,
                "source_file": document.source_file,
                "guideline_version": document.version,
                "metadata": chunk.metadata_json,
                "similarity_score": 1.0 - float(distance_value),
            }
            for chunk, document, distance_value in self.db.execute(stmt).all()
        ]

    def get_chunks(self, chunk_ids: list[int]) -> list[dict[str, Any]]:
        if not chunk_ids:
            return []
        stmt = (
            select(GuidelineChunk, GuidelineDocument)
            .join(GuidelineDocument, GuidelineChunk.document_id == GuidelineDocument.id)
            .where(GuidelineChunk.id.in_(chunk_ids))
        )
        by_id = {
            chunk.id: {
                "id": chunk.id,
                "content": chunk.content,
                "page_number": chunk.page_number,
                "section": chunk.section,
                "title": document.title,
                "source_file": document.source_file,
                "guideline_version": document.version,
            }
            for chunk, document in self.db.execute(stmt).all()
        }
        return [by_id[chunk_id] for chunk_id in chunk_ids if chunk_id in by_id]

    def list_sources(self) -> list[dict[str, Any]]:
        documents = self.db.scalars(select(GuidelineDocument).order_by(GuidelineDocument.created_at.desc())).all()
        return [{
            "source_file": doc.source_file,
            "title": doc.title,
            "version": doc.version,
            "chunk_count": len(doc.chunks),
            "last_ingested_at": doc.created_at,
        } for doc in documents]
