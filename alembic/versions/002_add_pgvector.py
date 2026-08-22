"""Enable pgvector extension and create the document_chunks table.

Revision ID: 002
Revises: 001
Create Date: 2026-08-21

Requires the ``vector`` extension to be enabled in Supabase:
    Dashboard → Database → Extensions → search "vector" → enable

The IVFFlat index (lists=100) gives sub-millisecond ANN search for
collections up to ~1 million chunks.  Increase ``lists`` proportionally
if you expect significantly more data.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision      = "002"
down_revision = "001"
branch_labels = None
depends_on    = None

# Dimensionality of the Google embedding model.
EMBEDDING_DIM = 768


def upgrade() -> None:
    # Enable the pgvector extension.  This is idempotent.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "document_chunks",
        sa.Column("id",                       sa.Integer,  primary_key=True, autoincrement=True),
        sa.Column("source_file",              sa.Text,     nullable=False),
        sa.Column("chunk_index",              sa.Integer,  nullable=False),
        sa.Column("page_content",             sa.Text,     nullable=False),
        sa.Column("chief_complaint_category", sa.Text,     nullable=True),
        sa.Column("specific_condition",       sa.Text,     nullable=True),
        sa.Column("clinical_subsection",      sa.Text,     nullable=True),
        sa.Column("char_count",               sa.Integer,  nullable=False),
        # pgvector stores the embedding as a fixed-width vector column.
        sa.Column(
            "embedding",
            sa.Text,   # placeholder type — replaced by raw DDL below
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        # Prevent duplicate chunks from the same PDF ingest run.
        sa.UniqueConstraint("source_file", "chunk_index", name="uq_chunk_source_index"),
    )

    # Alter the column to the proper vector type AFTER the table is created,
    # because SQLAlchemy's generic DDL doesn't know about pgvector natively.
    op.execute(
        f"ALTER TABLE document_chunks "
        f"ALTER COLUMN embedding TYPE vector({EMBEDDING_DIM}) "
        f"USING embedding::vector({EMBEDDING_DIM})"
    )

    # IVFFlat approximate-nearest-neighbour index (cosine distance).
    # lists ≈ sqrt(expected_row_count).  100 is a good starting point.
    op.execute(
        "CREATE INDEX ix_document_chunks_embedding "
        "ON document_chunks "
        "USING ivfflat (embedding vector_cosine_ops) "
        "WITH (lists = 100)"
    )

    # Standard B-tree indexes for metadata filtering.
    op.create_index("ix_doc_chunks_source",    "document_chunks", ["source_file"])
    op.create_index("ix_doc_chunks_category",  "document_chunks", ["chief_complaint_category"])
    op.create_index("ix_doc_chunks_condition", "document_chunks", ["specific_condition"])


def downgrade() -> None:
    op.drop_index("ix_doc_chunks_condition", table_name="document_chunks")
    op.drop_index("ix_doc_chunks_category",  table_name="document_chunks")
    op.drop_index("ix_doc_chunks_source",    table_name="document_chunks")
    op.execute("DROP INDEX IF EXISTS ix_document_chunks_embedding")
    op.drop_table("document_chunks")
    # We intentionally do NOT drop the vector extension — other tables may use it.
