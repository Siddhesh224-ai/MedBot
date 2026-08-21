"""Patient-facing encounter API routes.

These endpoints are the clean, database-backed API for the patient flow.
The existing /api/sessions/* routes remain untouched for backward compat.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import EncounterStatus, MessageRole
from ..repositories import EncounterRepository, HistoryRepository, PatientRepository
from ..schemas import (
    AnswerCreate,
    AnswerResponse,
    EncounterCreate,
    EncounterResponse,
    MessageCreate,
    MessageResponse,
    QuestionPlanResponse,
    SummaryGenerationResponse,
)
from ...services.question_planner import create_question_plan_for_encounter
from ...config import PERIODIC_EXTRACTION_INTERVAL
from ...history_schema import HistoryState
from ...auth import issue_visit_token, resolve_clinic_qr, verify_visit

router = APIRouter(prefix="/encounters", tags=["patient"])


@router.post("", response_model=EncounterResponse)
def create_encounter(body: EncounterCreate, response: Response, db: Session = Depends(get_db)):
    """Create a new patient encounter and a patient record."""
    patient_repo = PatientRepository(db)
    encounter_repo = EncounterRepository(db)

    clinic = resolve_clinic_qr(db, body.clinic_token)
    if not clinic:
        raise HTTPException(status_code=404, detail="This clinic QR code is invalid or has been replaced.")
    patient = patient_repo.create(
        name=body.patient_name,
        age=body.age,
        sex=body.sex,
        height=body.height,
        weight=body.weight,
        clinic_id=clinic.id,
    )
    encounter = encounter_repo.create(
        patient_id=patient.id,
        language=body.language,
        report_language=body.report_language,
        chief_complaint=body.chief_complaint,
        clinic_id=clinic.id,
    )
    # Mark as in progress immediately
    encounter_repo.update_status(encounter, EncounterStatus.INTAKE_IN_PROGRESS)
    issue_visit_token(encounter, response)
    if body.chief_complaint:
        try:
            create_question_plan_for_encounter(db, encounter)
        except Exception as exc:
            db.rollback()
            raise HTTPException(status_code=503, detail=f"Unable to create guideline question plan: {exc}") from exc
    db.commit()
    db.refresh(encounter)
    return encounter


def _patient_encounter(request: Request, db: Session, encounter_id: int):
    encounter = EncounterRepository(db).get(encounter_id)
    verify_visit(request, encounter)
    return encounter


@router.get("/{encounter_id}", response_model=EncounterResponse)
def get_encounter(encounter_id: int, request: Request, db: Session = Depends(get_db)):
    return _patient_encounter(request, db, encounter_id)


@router.post("/{encounter_id}/complaint", response_model=EncounterResponse)
def set_chief_complaint(encounter_id: int, body: dict, request: Request, db: Session = Depends(get_db)):
    repo = EncounterRepository(db)
    enc = _patient_encounter(request, db, encounter_id)
    complaint = body.get("complaint", "").strip()
    if not complaint:
        raise HTTPException(status_code=400, detail="Complaint text is required.")
    existing_plan = repo.get_question_plan(encounter_id)
    if existing_plan and complaint != enc.chief_complaint:
        raise HTTPException(
            status_code=409,
            detail="A question plan already exists; the chief complaint cannot be replaced.",
        )
    repo.set_chief_complaint(enc, complaint)
    try:
        create_question_plan_for_encounter(db, enc)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=f"Unable to create guideline question plan: {exc}") from exc
    db.commit()
    db.refresh(enc)
    return enc


@router.get("/{encounter_id}/question-plan", response_model=QuestionPlanResponse)
def get_question_plan(encounter_id: int, request: Request, db: Session = Depends(get_db)):
    repo = EncounterRepository(db)
    _patient_encounter(request, db, encounter_id)
    plan = repo.get_question_plan(encounter_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Question plan not found.")
    return plan


@router.get("/{encounter_id}/messages", response_model=list[MessageResponse])
def get_messages(encounter_id: int, request: Request, db: Session = Depends(get_db)):
    repo = EncounterRepository(db)
    _patient_encounter(request, db, encounter_id)
    return repo.get_messages(encounter_id)


@router.post("/{encounter_id}/messages", response_model=MessageResponse)
def add_message(encounter_id: int, body: MessageCreate, request: Request, db: Session = Depends(get_db)):
    repo = EncounterRepository(db)
    enc = _patient_encounter(request, db, encounter_id)
    if body.role != MessageRole.PATIENT:
        raise HTTPException(status_code=400, detail="Patient API accepts PATIENT messages only.")
    msg = repo.add_message(enc, body.role, body.content)
    db.commit()
    db.refresh(msg)
    return msg


@router.post("/{encounter_id}/answers", response_model=AnswerResponse)
def add_answer(encounter_id: int, body: AnswerCreate, request: Request, db: Session = Depends(get_db)):
    repo = EncounterRepository(db)
    enc = _patient_encounter(request, db, encounter_id)
    ans = repo.add_answer(enc, body.topic, body.question, body.answer, body.message_id)
    db.commit()
    db.refresh(ans)
    _maybe_run_periodic_extraction(db, encounter_id)
    return ans


def _maybe_run_periodic_extraction(
    db: Session, encounter_id: int, *, allow_final_pair: bool = False
) -> None:
    """Consume one complete answer batch without allowing analysis to break intake."""
    from ...services.periodic_extraction import analyze_answer_batch

    repo = EncounterRepository(db)
    encounter = repo.get(encounter_id)
    if not encounter:
        return
    available = repo.count_answers(encounter_id) - encounter.answers_analyzed_count
    batch_size = PERIODIC_EXTRACTION_INTERVAL
    if available < batch_size and allow_final_pair and available >= 2:
        batch_size = 2
    if available < batch_size:
        return
    batch = repo.get_answers_batch(
        encounter_id, encounter.answers_analyzed_count, batch_size
    )
    qa_pairs = [{"question": item.question, "answer": item.answer} for item in batch]
    try:
        analyze_answer_batch(
            db,
            encounter,
            qa_pairs,
            HistoryState.model_validate(encounter.history_snapshot or {}),
            {
                "answer_count": repo.count_answers(encounter_id),
                "ready_for_summary": encounter.ready_for_summary,
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        # Mark only this failed batch consumed so the next turn does not create
        # an accidental every-turn retry loop.
        encounter = EncounterRepository(db).get(encounter_id)
        if encounter:
            encounter.answers_analyzed_count += len(batch)
            db.commit()
        print(f"Periodic extraction failed for encounter {encounter_id}: {exc}")


@router.post("/{encounter_id}/complete", response_model=EncounterResponse)
def complete_encounter(encounter_id: int, request: Request, db: Session = Depends(get_db)):
    repo = EncounterRepository(db)
    enc = _patient_encounter(request, db, encounter_id)
    _maybe_run_periodic_extraction(db, encounter_id, allow_final_pair=True)
    enc = EncounterRepository(db).get(encounter_id)
    try:
        from ...services.soap_generator import generate_and_store_soap
        generate_and_store_soap(db, enc)
        repo.update_status(enc, EncounterStatus.READY_FOR_DOCTOR)
    except Exception as exc:
        db.rollback()
        enc = EncounterRepository(db).get(encounter_id)
        repo = EncounterRepository(db)
        repo.update_status(enc, EncounterStatus.SUMMARY_PENDING)
        print(f"SOAP generation pending for encounter {encounter_id}: {exc}")
    db.commit()
    db.refresh(enc)
    return enc


@router.post("/{encounter_id}/generate-summary", response_model=SummaryGenerationResponse)
def generate_summary(encounter_id: int, response: Response, request: Request, db: Session = Depends(get_db)):
    from ...services.soap_generator import generate_and_store_soap

    repo = EncounterRepository(db)
    encounter = _patient_encounter(request, db, encounter_id)
    try:
        report = generate_and_store_soap(db, encounter)
        repo.update_status(encounter, EncounterStatus.READY_FOR_DOCTOR)
        db.commit()
        db.refresh(report)
        return SummaryGenerationResponse(
            encounter_id=encounter_id,
            status="ready",
            report=report,
        )
    except Exception as exc:
        db.rollback()
        encounter = EncounterRepository(db).get(encounter_id)
        EncounterRepository(db).update_status(encounter, EncounterStatus.SUMMARY_PENDING)
        db.commit()
        response.status_code = 202
        return SummaryGenerationResponse(
            encounter_id=encounter_id,
            status="pending",
            error=str(exc),
        )
