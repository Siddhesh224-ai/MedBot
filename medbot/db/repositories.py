"""Repository classes for database access.

Each repository encapsulates all SQL operations for one domain area.
The API layer depends on these, not on SQLAlchemy sessions directly.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, func, desc
from sqlalchemy.orm import Session, joinedload

from .models import (
    Attachment,
    Encounter,
    EncounterAnswer,
    EncounterMessage,
    EncounterStatus,
    HistoryStateRecord,
    MessageRole,
    Patient,
    RedFlag,
    RedFlagSeverity,
    RedFlagSource,
    QuestionPlan,
    SOAPReport,
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PatientRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        name: str | None = None,
        age: str | None = None,
        sex: str | None = None,
        height: str | None = None,
        weight: str | None = None,
        phone: str | None = None,
        clinic_id: int | None = None,
    ) -> Patient:
        patient = Patient(
            name=name, age=age, sex=sex,
            height=height, weight=weight, phone=phone,
            clinic_id=clinic_id,
        )
        self.db.add(patient)
        self.db.flush()
        return patient

    def get(self, patient_id: int) -> Patient | None:
        return self.db.get(Patient, patient_id)


class EncounterRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        patient_id: int | None = None,
        session_id: str | None = None,
        language: str = "en",
        report_language: str = "en",
        chief_complaint: str | None = None,
        clinic_id: int | None = None,
    ) -> Encounter:
        encounter = Encounter(
            patient_id=patient_id,
            session_id=session_id,
            language=language,
            report_language=report_language,
            chief_complaint=chief_complaint,
            clinic_id=clinic_id,
            status=EncounterStatus.CREATED,
        )
        self.db.add(encounter)
        self.db.flush()
        return encounter

    def get(self, encounter_id: int, clinic_id: int | None = None) -> Encounter | None:
        if clinic_id is not None:
            return self.db.scalars(select(Encounter).where(
                Encounter.id == encounter_id,
                Encounter.clinic_id == clinic_id,
            )).first()
        return self.db.get(Encounter, encounter_id)

    def get_by_session_id(self, session_id: str, clinic_id: int | None = None) -> Encounter | None:
        stmt = select(Encounter).where(Encounter.session_id == session_id)
        if clinic_id is not None:
            stmt = stmt.where(Encounter.clinic_id == clinic_id)
        return self.db.scalars(stmt).first()

    def update_status(self, encounter: Encounter, status: EncounterStatus) -> Encounter:
        encounter.status = status
        if status in (EncounterStatus.READY_FOR_DOCTOR, EncounterStatus.COMPLETED):
            encounter.completed_at = _now()
        self.db.flush()
        return encounter

    def update_history(self, encounter: Encounter, history_data: dict) -> Encounter:
        encounter.history_snapshot = history_data
        self.db.flush()
        return encounter

    def update_report(
        self,
        encounter: Encounter,
        report_data: dict | None,
        report_markdown: str | None,
    ) -> Encounter:
        encounter.report_data = report_data
        encounter.report_markdown = report_markdown
        self.db.flush()
        return encounter

    def set_chief_complaint(self, encounter: Encounter, complaint: str) -> Encounter:
        encounter.chief_complaint = complaint
        self.db.flush()
        return encounter

    def get_question_plan(self, encounter_id: int) -> QuestionPlan | None:
        stmt = select(QuestionPlan).where(QuestionPlan.encounter_id == encounter_id)
        return self.db.scalars(stmt).first()

    def add_message(
        self, encounter: Encounter, role: MessageRole, content: str
    ) -> EncounterMessage:
        # Get next sequence number
        stmt = select(func.count()).where(EncounterMessage.encounter_id == encounter.id)
        count = self.db.scalars(stmt).one()
        msg = EncounterMessage(
            encounter_id=encounter.id,
            role=role,
            content=content,
            sequence_number=count,
        )
        self.db.add(msg)
        self.db.flush()
        return msg

    def get_messages(self, encounter_id: int) -> list[EncounterMessage]:
        stmt = (
            select(EncounterMessage)
            .where(EncounterMessage.encounter_id == encounter_id)
            .order_by(EncounterMessage.sequence_number)
        )
        return list(self.db.scalars(stmt))

    def count_answers(self, encounter_id: int) -> int:
        stmt = select(func.count()).where(EncounterAnswer.encounter_id == encounter_id)
        return self.db.scalars(stmt).one()

    def get_answers_batch(self, encounter_id: int, offset: int, limit: int = 3) -> list[EncounterAnswer]:
        stmt = (
            select(EncounterAnswer)
            .where(EncounterAnswer.encounter_id == encounter_id)
            .order_by(EncounterAnswer.id)
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt))

    def add_answer(
        self,
        encounter: Encounter,
        topic: str,
        question: str,
        answer: str,
        message_id: int | None = None,
    ) -> EncounterAnswer:
        ans = EncounterAnswer(
            encounter_id=encounter.id,
            message_id=message_id,
            topic=topic,
            question=question,
            answer=answer,
        )
        self.db.add(ans)
        self.db.flush()
        return ans

    def save_attachment_record(
        self,
        encounter: Encounter,
        filename: str,
        content_type: str | None = None,
        storage_path: str | None = None,
        size_bytes: int | None = None,
        kind: str | None = None,
        attachment_key: str | None = None,
    ) -> Attachment:
        att = Attachment(
            encounter_id=encounter.id,
            filename=filename,
            content_type=content_type,
            storage_path=storage_path,
            size_bytes=size_bytes,
            kind=kind,
            attachment_key=attachment_key,
        )
        self.db.add(att)
        self.db.flush()
        return att


class HistoryRepository:
    def __init__(self, db: Session):
        self.db = db

    def save(self, encounter: Encounter, data: dict) -> HistoryStateRecord:
        # Get current max version for this encounter
        stmt = select(func.max(HistoryStateRecord.version)).where(
            HistoryStateRecord.encounter_id == encounter.id
        )
        current_max = self.db.scalars(stmt).one() or 0

        record = HistoryStateRecord(
            encounter_id=encounter.id,
            version=current_max + 1,
            data=data,
        )
        self.db.add(record)
        self.db.flush()
        return record

    def get_latest(self, encounter_id: int) -> HistoryStateRecord | None:
        stmt = (
            select(HistoryStateRecord)
            .where(HistoryStateRecord.encounter_id == encounter_id)
            .order_by(desc(HistoryStateRecord.version))
            .limit(1)
        )
        return self.db.scalars(stmt).first()


class RedFlagRepository:
    def __init__(self, db: Session):
        self.db = db

    def add_detected(
        self, encounter: Encounter, description: str, severity: RedFlagSeverity
    ) -> RedFlag:
        existing = self.db.scalars(select(RedFlag).where(
            RedFlag.encounter_id == encounter.id,
            func.lower(RedFlag.description) == description.strip().lower(),
        )).first()
        if existing:
            rank = {
                RedFlagSeverity.INFO: 0,
                RedFlagSeverity.MODERATE: 1,
                RedFlagSeverity.URGENT: 2,
            }
            if rank[severity] > rank[existing.severity]:
                existing.severity = severity
            self.db.flush()
            return existing
        flag = RedFlag(
            encounter_id=encounter.id,
            description=description.strip(),
            severity=severity,
            source=RedFlagSource.LLM,
        )
        self.db.add(flag)
        self.db.flush()
        return flag

    def list_for_encounter(self, encounter_id: int) -> list[RedFlag]:
        return list(self.db.scalars(
            select(RedFlag).where(RedFlag.encounter_id == encounter_id).order_by(RedFlag.created_at)
        ))


class SOAPReportRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, encounter_id: int) -> SOAPReport | None:
        return self.db.scalars(
            select(SOAPReport).where(SOAPReport.encounter_id == encounter_id)
        ).first()

    def save(self, encounter: Encounter, data: dict) -> SOAPReport:
        report = self.get(encounter.id)
        if report:
            return report
        report = SOAPReport(encounter_id=encounter.id, **data)
        self.db.add(report)
        self.db.flush()
        return report


class DoctorRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_queue(self, clinic_id: int, limit: int = 200) -> list[Encounter]:
        """Return one clinic's encounters in waiting-room arrival order."""
        stmt = (
            select(Encounter)
            .options(
                joinedload(Encounter.patient),
                joinedload(Encounter.red_flags),
                joinedload(Encounter.attachments),
            )
            .where(
                Encounter.clinic_id == clinic_id,
                Encounter.status != EncounterStatus.CANCELLED,
            )
            .order_by(Encounter.started_at)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).unique())

    def get_encounter_overview(self, encounter_id: int, clinic_id: int) -> Encounter | None:
        stmt = (
            select(Encounter)
            .options(
                joinedload(Encounter.patient),
                joinedload(Encounter.red_flags),
                joinedload(Encounter.attachments),
                joinedload(Encounter.soap_report),
                joinedload(Encounter.messages),
            )
            .where(Encounter.id == encounter_id, Encounter.clinic_id == clinic_id)
        )
        return self.db.scalars(stmt).unique().first()
