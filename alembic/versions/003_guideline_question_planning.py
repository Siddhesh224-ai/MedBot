"""Add versioned guidelines and encounter question plans.

Revision ID: 003
Revises: 002
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None

EMBEDDING_DIM = 768


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "guideline_documents",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("source_file", sa.String(500), nullable=False),
        sa.Column("version", sa.String(100), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("page_count", sa.Integer, nullable=False),
        sa.Column("metadata_json", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "uq_guideline_document_source_version", "guideline_documents",
        ["source_file", "version"], unique=True,
    )
    op.create_table(
        "guideline_chunks",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("document_id", sa.Integer, sa.ForeignKey("guideline_documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer, nullable=False),
        sa.Column("page_number", sa.Integer, nullable=False),
        sa.Column("section", sa.String(500), nullable=True),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("embedding", sa.Text, nullable=False),
        sa.Column("metadata_json", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute(
        f"ALTER TABLE guideline_chunks ALTER COLUMN embedding "
        f"TYPE vector({EMBEDDING_DIM}) USING embedding::vector({EMBEDDING_DIM})"
    )
    op.create_index("uq_guideline_chunk_document_index", "guideline_chunks", ["document_id", "chunk_index"], unique=True)
    op.create_index("ix_guideline_chunks_document_id", "guideline_chunks", ["document_id"])
    op.execute(
        "CREATE INDEX ix_guideline_chunks_embedding ON guideline_chunks "
        "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
    )
    op.create_table(
        "question_plans",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("encounter_id", sa.Integer, sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("complaint_category", sa.String(255), nullable=False),
        sa.Column("questions", JSONB, nullable=False),
        sa.Column("guideline_chunk_ids", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("question_plans")
    op.execute("DROP INDEX IF EXISTS ix_guideline_chunks_embedding")
    op.drop_table("guideline_chunks")
    op.drop_table("guideline_documents")
