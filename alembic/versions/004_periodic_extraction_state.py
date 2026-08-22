"""Track periodic extraction progress and summary readiness.

Revision ID: 004
Revises: 003
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "encounters",
        sa.Column("answers_analyzed_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "encounters",
        sa.Column("ready_for_summary", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("encounters", "ready_for_summary")
    op.drop_column("encounters", "answers_analyzed_count")
