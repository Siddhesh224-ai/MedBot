"""Add clinic authentication, QR ownership, and patient visit access.

Revision ID: 005
Revises: 004
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("clinics", sa.Column("slug", sa.String(120), nullable=True))
    op.add_column("clinics", sa.Column("qr_token_hash", sa.String(64), nullable=True))
    op.add_column("clinics", sa.Column("qr_token_encrypted", sa.Text(), nullable=True))
    op.add_column("clinics", sa.Column("qr_rotated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_clinics_slug", "clinics", ["slug"], unique=True)
    op.create_index("ix_clinics_qr_token_hash", "clinics", ["qr_token_hash"], unique=True)

    op.create_table(
        "clinic_accounts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("clinic_id", sa.Integer(), sa.ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(500), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_clinic_accounts_email", "clinic_accounts", ["email"], unique=True)

    op.create_table(
        "clinic_auth_sessions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("clinic_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("csrf_token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_clinic_auth_sessions_token_hash", "clinic_auth_sessions", ["token_hash"], unique=True)
    op.create_index("ix_clinic_auth_sessions_account_id", "clinic_auth_sessions", ["account_id"])

    op.add_column("encounters", sa.Column("patient_access_token_hash", sa.String(64), nullable=True))
    op.add_column("encounters", sa.Column("patient_access_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_encounters_patient_access_token_hash", "encounters", ["patient_access_token_hash"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_encounters_patient_access_token_hash", table_name="encounters")
    op.drop_column("encounters", "patient_access_expires_at")
    op.drop_column("encounters", "patient_access_token_hash")
    op.drop_table("clinic_auth_sessions")
    op.drop_table("clinic_accounts")
    op.drop_index("ix_clinics_qr_token_hash", table_name="clinics")
    op.drop_index("ix_clinics_slug", table_name="clinics")
    op.drop_column("clinics", "qr_rotated_at")
    op.drop_column("clinics", "qr_token_encrypted")
    op.drop_column("clinics", "qr_token_hash")
    op.drop_column("clinics", "slug")
