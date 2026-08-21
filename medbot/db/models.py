"""SQLAlchemy 2.x ORM models for the MedicalChatBOT database.

All models use integer surrogate primary keys internally.
The public API exposes UUID strings derived from these IDs.
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from ..config import EMBEDDING_DIMENSIONS

from .database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class EncounterStatus(str, enum.Enum):
    CREATED = "CREATED"
    INTAKE_IN_PROGRESS = "INTAKE_IN_PROGRESS"
    READY_FOR_DOCTOR = "READY_FOR_DOCTOR"
    WITH_DOCTOR = "WITH_DOCTOR"
    COMPLETED = "COMPLETED"
    SUMMARY_PENDING = "SUMMARY_PENDING"
    CANCELLED = "CANCELLED"


class MessageRole(str, enum.Enum):
    PATIENT = "PATIENT"
    ASSISTANT = "ASSISTANT"
    SYSTEM = "SYSTEM"


class RedFlagSeverity(str, enum.Enum):
    INFO = "INFO"
    MODERATE = "MODERATE"
    URGENT = "URGENT"


class RedFlagSource(str, enum.Enum):
    SYSTEM = "SYSTEM"
    LLM = "LLM"
    DOCTOR = "DOCTOR"


class RedFlagStatus(str, enum.Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class Clinic(Base):
    __tablename__ = "clinics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    qr_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    qr_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    qr_rotated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)

    doctors: Mapped[list[Doctor]] = relationship("Doctor", back_populates="clinic")
    patients: Mapped[list[Patient]] = relationship("Patient", back_populates="clinic")
    encounters: Mapped[list[Encounter]] = relationship("Encounter", back_populates="clinic")
    account: Mapped[ClinicAccount | None] = relationship(
        "ClinicAccount", back_populates="clinic", uselist=False, cascade="all, delete-orphan"
    )


class ClinicAccount(Base):
    """The single clinic/doctor login used by the current product."""

    __tablename__ = "clinic_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clinic_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(500), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)

    clinic: Mapped[Clinic] = relationship("Clinic", back_populates="account")
    sessions: Mapped[list[ClinicAuthSession]] = relationship(
        "ClinicAuthSession", back_populates="account", cascade="all, delete-orphan"
    )


class ClinicAuthSession(Base):
    __tablename__ = "clinic_auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("clinic_accounts.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)

    account: Mapped[ClinicAccount] = relationship("ClinicAccount", back_populates="sessions")

    __table_args__ = (Index("ix_clinic_auth_sessions_account_id", "account_id"),)


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clinic_id: Mapped[int] = mapped_column(Integer, ForeignKey("clinics.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(100), nullable=False, default="doctor")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)

    clinic: Mapped[Clinic] = relationship("Clinic", back_populates="doctors")
    encounters: Mapped[list[Encounter]] = relationship("Encounter", back_populates="doctor")


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clinic_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("clinics.id"), nullable=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    age: Mapped[str | None] = mapped_column(String(20), nullable=True)
    sex: Mapped[str | None] = mapped_column(String(50), nullable=True)
    height: Mapped[str | None] = mapped_column(String(30), nullable=True)
    weight: Mapped[str | None] = mapped_column(String(30), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)

    clinic: Mapped[Clinic | None] = relationship("Clinic", back_populates="patients")
    encounters: Mapped[list[Encounter]] = relationship("Encounter", back_populates="patient")


class Encounter(Base):
    __tablename__ = "encounters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # session_id maps to the disk-based session folder name for backward compat
    session_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True, index=True)
    clinic_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("clinics.id"), nullable=True)
    patient_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("patients.id"), nullable=True)
    doctor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("doctors.id"), nullable=True)

    status: Mapped[EncounterStatus] = mapped_column(
        Enum(EncounterStatus, name="encounter_status"),
        nullable=False,
        default=EncounterStatus.CREATED,
    )
    chief_complaint: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="en")
    report_language: Mapped[str] = mapped_column(String(10), nullable=False, default="en")

    # Structured history snapshot (JSONB) — updated each turn
    history_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Final report as JSON
    report_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Doctor-facing markdown
    report_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    answers_analyzed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ready_for_summary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    patient_access_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    patient_access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)

    clinic: Mapped[Clinic | None] = relationship("Clinic", back_populates="encounters")
    patient: Mapped[Patient | None] = relationship("Patient", back_populates="encounters")
    doctor: Mapped[Doctor | None] = relationship("Doctor", back_populates="encounters")
    messages: Mapped[list[EncounterMessage]] = relationship(
        "EncounterMessage", back_populates="encounter", order_by="EncounterMessage.sequence_number"
    )
    answers: Mapped[list[EncounterAnswer]] = relationship("EncounterAnswer", back_populates="encounter")
    history_states: Mapped[list[HistoryStateRecord]] = relationship("HistoryStateRecord", back_populates="encounter")
    soap_report: Mapped[SOAPReport | None] = relationship("SOAPReport", back_populates="encounter", uselist=False)
    red_flags: Mapped[list[RedFlag]] = relationship("RedFlag", back_populates="encounter")
    attachments: Mapped[list[Attachment]] = relationship("Attachment", back_populates="encounter")
    question_plan: Mapped[QuestionPlan | None] = relationship(
        "QuestionPlan", back_populates="encounter", uselist=False,
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_encounters_clinic_id", "clinic_id"),
        Index("ix_encounters_patient_id", "patient_id"),
        Index("ix_encounters_doctor_id", "doctor_id"),
        Index("ix_encounters_status", "status"),
        Index("ix_encounters_created_at", "created_at"),
        Index("ix_encounters_updated_at", "updated_at"),
    )


class EncounterMessage(Base):
    __tablename__ = "encounter_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[int] = mapped_column(Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[MessageRole] = mapped_column(Enum(MessageRole, name="message_role"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)

    encounter: Mapped[Encounter] = relationship("Encounter", back_populates="messages")
    answers: Mapped[list[EncounterAnswer]] = relationship("EncounterAnswer", back_populates="message")

    __table_args__ = (
        Index("ix_encounter_messages_encounter_id", "encounter_id"),
    )


class EncounterAnswer(Base):
    __tablename__ = "encounter_answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[int] = mapped_column(Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False)
    message_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("encounter_messages.id"), nullable=True)
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)

    encounter: Mapped[Encounter] = relationship("Encounter", back_populates="answers")
    message: Mapped[EncounterMessage | None] = relationship("EncounterMessage", back_populates="answers")


class HistoryStateRecord(Base):
    __tablename__ = "history_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[int] = mapped_column(Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)

    encounter: Mapped[Encounter] = relationship("Encounter", back_populates="history_states")


class SOAPReport(Base):
    __tablename__ = "soap_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[int] = mapped_column(Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False, unique=True)
    subjective: Mapped[str | None] = mapped_column(Text, nullable=True)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    assessment_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)

    encounter: Mapped[Encounter] = relationship("Encounter", back_populates="soap_report")


class RedFlag(Base):
    __tablename__ = "red_flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[int] = mapped_column(Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[RedFlagSeverity] = mapped_column(Enum(RedFlagSeverity, name="red_flag_severity"), nullable=False, default=RedFlagSeverity.INFO)
    source: Mapped[RedFlagSource] = mapped_column(Enum(RedFlagSource, name="red_flag_source"), nullable=False, default=RedFlagSource.SYSTEM)
    status: Mapped[RedFlagStatus] = mapped_column(Enum(RedFlagStatus, name="red_flag_status"), nullable=False, default=RedFlagStatus.OPEN)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(255), nullable=True)

    encounter: Mapped[Encounter] = relationship("Encounter", back_populates="red_flags")


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[int] = mapped_column(Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False)
    # attachment_key matches the disk-based attachment id for backward compat
    attachment_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    kind: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)

    encounter: Mapped[Encounter] = relationship("Encounter", back_populates="attachments")

    __table_args__ = (
        Index("ix_attachments_encounter_id", "encounter_id"),
    )


class GuidelineDocument(Base):
    """A versioned source PDF ingested by an offline/admin operation."""

    __tablename__ = "guideline_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_file: Mapped[str] = mapped_column(String(500), nullable=False)
    version: Mapped[str] = mapped_column(String(100), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)

    chunks: Mapped[list[GuidelineChunk]] = relationship(
        "GuidelineChunk", back_populates="document", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("uq_guideline_document_source_version", "source_file", "version", unique=True),
    )


class GuidelineChunk(Base):
    __tablename__ = "guideline_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("guideline_documents.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    section: Mapped[str | None] = mapped_column(String(500), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)

    document: Mapped[GuidelineDocument] = relationship("GuidelineDocument", back_populates="chunks")

    __table_args__ = (
        Index("uq_guideline_chunk_document_index", "document_id", "chunk_index", unique=True),
        Index("ix_guideline_chunks_document_id", "document_id"),
    )


class QuestionPlan(Base):
    """The immutable initial question plan generated once for an encounter."""

    __tablename__ = "question_plans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    encounter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("encounters.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    complaint_category: Mapped[str] = mapped_column(String(255), nullable=False)
    questions: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    guideline_chunk_ids: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)

    encounter: Mapped[Encounter] = relationship("Encounter", back_populates="question_plan")
