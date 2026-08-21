"""Pydantic request/response schemas for the database-backed API.

These are separate from the SQLAlchemy ORM models to keep the API surface
clean and avoid leaking internal DB details.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from .models import EncounterStatus, MessageRole, RedFlagSeverity, RedFlagSource, RedFlagStatus


# ---------------------------------------------------------------------------
# Patient schemas
# ---------------------------------------------------------------------------

class PatientCreate(BaseModel):
    name: str | None = None
    age: str | None = None
    sex: str | None = None
    height: str | None = None
    weight: str | None = None
    phone: str | None = None


class PatientResponse(BaseModel):
    id: int
    name: str | None
    age: str | None
    sex: str | None
    height: str | None
    weight: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Encounter schemas
# ---------------------------------------------------------------------------

class EncounterCreate(BaseModel):
    clinic_token: str = Field(min_length=20, max_length=200)
    patient_name: str | None = None
    age: str | None = None
    sex: str | None = None
    height: str | None = None
    weight: str | None = None
    language: str = "en"
    report_language: str = "en"
    chief_complaint: str | None = None


class EncounterResponse(BaseModel):
    id: int
    session_id: str | None
    patient_id: int | None
    status: EncounterStatus
    chief_complaint: str | None
    language: str
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class EncounterStatusUpdate(BaseModel):
    status: EncounterStatus


class PlannedQuestionResponse(BaseModel):
    topic: str
    question: str
    priority: int


class QuestionPlanResponse(BaseModel):
    id: int
    encounter_id: int
    complaint_category: str
    questions: list[PlannedQuestionResponse]
    guideline_chunk_ids: list[int]
    model_name: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Message schemas
# ---------------------------------------------------------------------------

class MessageCreate(BaseModel):
    role: MessageRole
    content: str = Field(min_length=1)


class MessageResponse(BaseModel):
    id: int
    encounter_id: int
    role: MessageRole
    content: str
    sequence_number: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Answer schemas
# ---------------------------------------------------------------------------

class AnswerCreate(BaseModel):
    topic: str
    question: str
    answer: str
    message_id: int | None = None


class AnswerResponse(BaseModel):
    id: int
    encounter_id: int
    topic: str
    question: str
    answer: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# History state schemas
# ---------------------------------------------------------------------------

class HistoryStateResponse(BaseModel):
    id: int
    encounter_id: int
    version: int
    data: dict[str, Any]
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# SOAP report schemas
# ---------------------------------------------------------------------------

class SOAPReportResponse(BaseModel):
    id: int
    encounter_id: int
    subjective: str | None
    objective: str | None
    assessment_notes: str | None
    plan_notes: str | None
    version: int
    updated_at: datetime

    model_config = {"from_attributes": True}


class SummaryGenerationResponse(BaseModel):
    encounter_id: int
    status: str
    report: SOAPReportResponse | None = None
    error: str | None = None


# ---------------------------------------------------------------------------
# Red flag schemas
# ---------------------------------------------------------------------------

class RedFlagResponse(BaseModel):
    id: int
    encounter_id: int
    description: str
    severity: RedFlagSeverity
    source: RedFlagSource
    status: RedFlagStatus
    created_at: datetime
    acknowledged_at: datetime | None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Attachment schemas
# ---------------------------------------------------------------------------

class AttachmentResponse(BaseModel):
    id: int
    encounter_id: int
    attachment_key: str | None
    filename: str
    content_type: str | None
    size_bytes: int | None
    kind: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Doctor dashboard schemas
# ---------------------------------------------------------------------------

class DoctorQueueItem(BaseModel):
    """One row in the doctor's waiting room list."""
    encounter_id: int
    session_id: str | None
    patient_name: str | None
    age: str | None
    sex: str | None
    chief_complaint: str | None
    status: EncounterStatus
    language: str
    started_at: datetime
    completed_at: datetime | None
    has_urgent_red_flag: bool
    attachment_count: int

    model_config = {"from_attributes": True}


class DoctorEncounterOverview(BaseModel):
    """Full encounter summary for the doctor's chart view."""
    encounter_id: int
    session_id: str | None
    status: EncounterStatus
    language: str
    started_at: datetime
    completed_at: datetime | None

    patient: PatientResponse | None
    chief_complaint: str | None

    history_state: dict[str, Any] | None
    report_data: dict[str, Any] | None
    report_markdown: str | None

    soap_report: SOAPReportResponse | None
    red_flags: list[RedFlagResponse]
    attachments: list[AttachmentResponse]
    message_count: int
    transcript: str = ""
    clinical_brief: dict[str, Any]

    model_config = {"from_attributes": True}
