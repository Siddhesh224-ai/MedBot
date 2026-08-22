"""Initial database schema

Revision ID: 001
Revises: 
Create Date: 2026-08-21

Creates all tables for Phase 1 PostgreSQL Foundation:
- clinics
- doctors  
- patients
- encounters
- encounter_messages
- encounter_answers
- history_states
- soap_reports
- red_flags
- attachments
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

# revision identifiers, used by Alembic.
revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- enums ---
    encounter_status = sa.Enum(
        "CREATED", "INTAKE_IN_PROGRESS", "READY_FOR_DOCTOR", "WITH_DOCTOR",
        "COMPLETED", "SUMMARY_PENDING", "CANCELLED",
        name="encounter_status",
    )
    message_role = sa.Enum("PATIENT", "ASSISTANT", "SYSTEM", name="message_role")
    red_flag_severity = sa.Enum("INFO", "MODERATE", "URGENT", name="red_flag_severity")
    red_flag_source = sa.Enum("SYSTEM", "LLM", "DOCTOR", name="red_flag_source")
    red_flag_status = sa.Enum("OPEN", "ACKNOWLEDGED", "RESOLVED", name="red_flag_status")

    # --- clinics ---
    op.create_table(
        "clinics",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # --- doctors ---
    op.create_table(
        "doctors",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("clinic_id", sa.Integer, sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("role", sa.String(100), nullable=False, server_default="doctor"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # --- patients ---
    op.create_table(
        "patients",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("clinic_id", sa.Integer, sa.ForeignKey("clinics.id"), nullable=True),
        sa.Column("name", sa.String(255), nullable=True),
        sa.Column("age", sa.String(20), nullable=True),
        sa.Column("sex", sa.String(50), nullable=True),
        sa.Column("height", sa.String(30), nullable=True),
        sa.Column("weight", sa.String(30), nullable=True),
        sa.Column("phone", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # --- encounters ---
    op.create_table(
        "encounters",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.String(255), nullable=True, unique=True),
        sa.Column("clinic_id", sa.Integer, sa.ForeignKey("clinics.id"), nullable=True),
        sa.Column("patient_id", sa.Integer, sa.ForeignKey("patients.id"), nullable=True),
        sa.Column("doctor_id", sa.Integer, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("status", encounter_status, nullable=False, server_default="CREATED"),
        sa.Column("chief_complaint", sa.Text, nullable=True),
        sa.Column("language", sa.String(10), nullable=False, server_default="en"),
        sa.Column("report_language", sa.String(10), nullable=False, server_default="en"),
        sa.Column("history_snapshot", JSONB, nullable=True),
        sa.Column("report_data", JSONB, nullable=True),
        sa.Column("report_markdown", sa.Text, nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_encounters_clinic_id", "encounters", ["clinic_id"])
    op.create_index("ix_encounters_patient_id", "encounters", ["patient_id"])
    op.create_index("ix_encounters_doctor_id", "encounters", ["doctor_id"])
    op.create_index("ix_encounters_status", "encounters", ["status"])
    op.create_index("ix_encounters_created_at", "encounters", ["created_at"])
    op.create_index("ix_encounters_updated_at", "encounters", ["updated_at"])
    op.create_index("ix_encounters_session_id", "encounters", ["session_id"])

    # --- encounter_messages ---
    op.create_table(
        "encounter_messages",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("encounter_id", sa.Integer, sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", message_role, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("sequence_number", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_encounter_messages_encounter_id", "encounter_messages", ["encounter_id"])

    # --- encounter_answers ---
    op.create_table(
        "encounter_answers",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("encounter_id", sa.Integer, sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", sa.Integer, sa.ForeignKey("encounter_messages.id"), nullable=True),
        sa.Column("topic", sa.String(255), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # --- history_states ---
    op.create_table(
        "history_states",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("encounter_id", sa.Integer, sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # --- soap_reports ---
    op.create_table(
        "soap_reports",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("encounter_id", sa.Integer, sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("subjective", sa.Text, nullable=True),
        sa.Column("objective", sa.Text, nullable=True),
        sa.Column("assessment_notes", sa.Text, nullable=True),
        sa.Column("plan_notes", sa.Text, nullable=True),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # --- red_flags ---
    op.create_table(
        "red_flags",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("encounter_id", sa.Integer, sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("severity", red_flag_severity, nullable=False, server_default="INFO"),
        sa.Column("source", red_flag_source, nullable=False, server_default="SYSTEM"),
        sa.Column("status", red_flag_status, nullable=False, server_default="OPEN"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.String(255), nullable=True),
    )

    # --- attachments ---
    op.create_table(
        "attachments",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("encounter_id", sa.Integer, sa.ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attachment_key", sa.String(255), nullable=True),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column("content_type", sa.String(200), nullable=True),
        sa.Column("storage_path", sa.String(1000), nullable=True),
        sa.Column("size_bytes", sa.BigInteger, nullable=True),
        sa.Column("kind", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_attachments_encounter_id", "attachments", ["encounter_id"])


def downgrade() -> None:
    op.drop_table("attachments")
    op.drop_table("red_flags")
    op.drop_table("soap_reports")
    op.drop_table("history_states")
    op.drop_table("encounter_answers")
    op.drop_table("encounter_messages")
    op.drop_table("encounters")
    op.drop_table("patients")
    op.drop_table("doctors")
    op.drop_table("clinics")

    # Drop enums
    for name in ("encounter_status", "message_role", "red_flag_severity", "red_flag_source", "red_flag_status"):
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
