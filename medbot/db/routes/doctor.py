"""Authenticated, clinic-scoped doctor APIs."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ...auth import ClinicPrincipal, get_current_clinic, require_clinic_csrf
from ...config import SESSIONS_DIR
from ...services.doctor_handoff import build_doctor_handoff
from ..database import get_db
from ..models import EncounterStatus, RedFlagSeverity
from ..repositories import DoctorRepository, EncounterRepository, HistoryRepository
from ..schemas import (
    AttachmentResponse,
    DoctorEncounterOverview,
    DoctorQueueItem,
    EncounterStatusUpdate,
    HistoryStateResponse,
    MessageResponse,
    PatientResponse,
    SOAPReportResponse,
)

router = APIRouter(prefix="/doctor", tags=["doctor"])


def _transcript(encounter) -> str:
    if encounter.messages:
        return "\n\n".join(
            f"{'PATIENT' if item.role.value == 'PATIENT' else 'ASSISTANT'}: {item.content}"
            for item in encounter.messages if item.role.value != "SYSTEM"
        )
    if encounter.session_id:
        root = Path(os.environ.get("MEDBOT_SESSIONS_DIR", SESSIONS_DIR)).resolve()
        path = (root / encounter.session_id / "transcript.txt").resolve()
        if root in path.parents and path.is_file():
            return path.read_text(encoding="utf-8")
    return ""


@router.get("/queue", response_model=list[DoctorQueueItem])
def get_doctor_queue(
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    encounters = DoctorRepository(db).get_queue(principal.clinic.id)
    return [DoctorQueueItem(
        encounter_id=enc.id,
        session_id=enc.session_id,
        patient_name=enc.patient.name if enc.patient else None,
        age=enc.patient.age if enc.patient else None,
        sex=enc.patient.sex if enc.patient else None,
        chief_complaint=enc.chief_complaint,
        status=enc.status,
        language=enc.language,
        started_at=enc.started_at,
        completed_at=enc.completed_at,
        has_urgent_red_flag=any(rf.severity == RedFlagSeverity.URGENT for rf in enc.red_flags),
        attachment_count=len(enc.attachments),
    ) for enc in encounters]


@router.get("/encounters/{encounter_id}", response_model=DoctorEncounterOverview)
def get_doctor_encounter(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    enc = DoctorRepository(db).get_encounter_overview(encounter_id, principal.clinic.id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    return DoctorEncounterOverview(
        encounter_id=enc.id,
        session_id=enc.session_id,
        status=enc.status,
        language=enc.language,
        started_at=enc.started_at,
        completed_at=enc.completed_at,
        patient=PatientResponse.model_validate(enc.patient) if enc.patient else None,
        chief_complaint=enc.chief_complaint,
        history_state=enc.history_snapshot,
        report_data=enc.report_data,
        report_markdown=enc.report_markdown,
        soap_report=SOAPReportResponse.model_validate(enc.soap_report) if enc.soap_report else None,
        red_flags=list(enc.red_flags),
        attachments=list(enc.attachments),
        message_count=len(enc.messages),
        transcript=_transcript(enc),
        clinical_brief=build_doctor_handoff(enc.history_snapshot, list(enc.red_flags), enc.chief_complaint),
    )


def _owned_encounter(db: Session, clinic_id: int, encounter_id: int):
    enc = EncounterRepository(db).get(encounter_id, clinic_id=clinic_id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    return enc


@router.get("/encounters/{encounter_id}/messages", response_model=list[MessageResponse])
def get_encounter_messages(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    _owned_encounter(db, principal.clinic.id, encounter_id)
    return [MessageResponse.model_validate(m) for m in EncounterRepository(db).get_messages(encounter_id)]


@router.get("/encounters/{encounter_id}/summary", response_model=SOAPReportResponse)
def get_encounter_summary(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    encounter = DoctorRepository(db).get_encounter_overview(encounter_id, principal.clinic.id)
    if not encounter:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    if not encounter.soap_report:
        raise HTTPException(status_code=404, detail="Clinical summary is pending; structured history remains available.")
    return SOAPReportResponse.model_validate(encounter.soap_report)


@router.get("/encounters/{encounter_id}/history", response_model=HistoryStateResponse | None)
def get_encounter_history(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    _owned_encounter(db, principal.clinic.id, encounter_id)
    record = HistoryRepository(db).get_latest(encounter_id)
    return HistoryStateResponse.model_validate(record) if record else None


@router.get("/encounters/{encounter_id}/attachments", response_model=list[AttachmentResponse])
def get_encounter_attachments(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    return list(_owned_encounter(db, principal.clinic.id, encounter_id).attachments)


@router.get("/encounters/{encounter_id}/attachments/{attachment_id}/file")
def get_attachment_file(
    encounter_id: int,
    attachment_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    encounter = _owned_encounter(db, principal.clinic.id, encounter_id)
    attachment = next((item for item in encounter.attachments if item.id == attachment_id), None)
    if not attachment or not attachment.storage_path:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    root = Path(os.environ.get("MEDBOT_SESSIONS_DIR", SESSIONS_DIR)).resolve()
    path = Path(attachment.storage_path).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment file not found.")
    return FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.filename,
        content_disposition_type="inline",
    )


@router.patch("/encounters/{encounter_id}/status", response_model=dict)
def update_encounter_status(
    encounter_id: int,
    body: EncounterStatusUpdate,
    principal: ClinicPrincipal = Depends(require_clinic_csrf),
    db: Session = Depends(get_db),
):
    encounter = _owned_encounter(db, principal.clinic.id, encounter_id)
    EncounterRepository(db).update_status(encounter, body.status)
    db.commit()
    return {"encounter_id": encounter_id, "status": body.status}
