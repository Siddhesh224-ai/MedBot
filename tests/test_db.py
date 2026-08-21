"""Database integration tests for Phase 1 PostgreSQL Foundation.

Run with:
    PYTHONPATH=. DATABASE_URL="postgresql+psycopg://..." .venv/bin/pytest tests/test_db.py -v

Uses a separate test database, isolated via transactions that are rolled back after each test.
"""

from __future__ import annotations

import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

# Skip all tests if DATABASE_URL is not configured
DATABASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="DATABASE_URL is not set. Set it to run database integration tests.",
)


@pytest.fixture(scope="module")
def engine():
    if not DATABASE_URL:
        pytest.skip("DATABASE_URL not set")
    from medbot.db.database import Base
    import medbot.db.models  # noqa: F401

    eng = create_engine(DATABASE_URL, echo=False)
    Base.metadata.create_all(eng)
    yield eng
    # Teardown: drop all tables we created
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture()
def db(engine):
    """Each test gets a rolled-back transaction."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def clinic(db):
    from medbot.db.models import Clinic
    item = Clinic(
        name="Fixture Clinic",
        slug="fixture-clinic",
        qr_token_hash="1" * 64,
        qr_token_encrypted="encrypted-test-token",
    )
    db.add(item)
    db.flush()
    return item


# ---------------------------------------------------------------------------
# Test 1: Database connection
# ---------------------------------------------------------------------------
def test_db_connection(db):
    result = db.execute(__import__("sqlalchemy").text("SELECT 1")).scalar()
    assert result == 1


# ---------------------------------------------------------------------------
# Test 2: Create clinic
# ---------------------------------------------------------------------------
def test_create_clinic(db):
    from medbot.db.models import Clinic
    clinic = Clinic(
        name="Test Clinic",
        slug="test-clinic",
        qr_token_hash="2" * 64,
        qr_token_encrypted="encrypted-test-token",
    )
    db.add(clinic)
    db.flush()
    assert clinic.id is not None
    assert clinic.name == "Test Clinic"


# ---------------------------------------------------------------------------
# Test 3: Create patient
# ---------------------------------------------------------------------------
def test_create_patient(db):
    from medbot.db.repositories import PatientRepository
    repo = PatientRepository(db)
    patient = repo.create(name="Asha Rao", age="34", sex="Female")
    assert patient.id is not None
    assert patient.name == "Asha Rao"
    assert patient.age == "34"
    assert patient.sex == "Female"


# ---------------------------------------------------------------------------
# Test 4: Create encounter
# ---------------------------------------------------------------------------
def test_create_encounter(db):
    from medbot.db.repositories import EncounterRepository, PatientRepository
    from medbot.db.models import EncounterStatus

    p_repo = PatientRepository(db)
    e_repo = EncounterRepository(db)

    patient = p_repo.create(name="Raj Kumar")
    encounter = e_repo.create(patient_id=patient.id, language="en", session_id="test-session-001")
    e_repo.update_status(encounter, EncounterStatus.INTAKE_IN_PROGRESS)

    assert encounter.id is not None
    assert encounter.patient_id == patient.id
    assert encounter.status == EncounterStatus.INTAKE_IN_PROGRESS
    assert encounter.session_id == "test-session-001"


# ---------------------------------------------------------------------------
# Test 5: Add messages to encounter
# ---------------------------------------------------------------------------
def test_add_messages(db):
    from medbot.db.repositories import EncounterRepository, PatientRepository
    from medbot.db.models import MessageRole

    p_repo = PatientRepository(db)
    e_repo = EncounterRepository(db)

    patient = p_repo.create(name="Test Patient")
    encounter = e_repo.create(patient_id=patient.id)

    msg1 = e_repo.add_message(encounter, MessageRole.ASSISTANT, "Hello! What brings you in today?")
    msg2 = e_repo.add_message(encounter, MessageRole.PATIENT, "I have a headache.")

    messages = e_repo.get_messages(encounter.id)
    assert len(messages) == 2
    assert messages[0].role == MessageRole.ASSISTANT
    assert messages[1].role == MessageRole.PATIENT
    assert messages[1].content == "I have a headache."
    assert messages[0].sequence_number == 0
    assert messages[1].sequence_number == 1


# ---------------------------------------------------------------------------
# Test 6: Add structured answers
# ---------------------------------------------------------------------------
def test_add_answers(db):
    from medbot.db.repositories import EncounterRepository, PatientRepository

    p_repo = PatientRepository(db)
    e_repo = EncounterRepository(db)

    patient = p_repo.create(name="Test Patient")
    encounter = e_repo.create(patient_id=patient.id)

    ans = e_repo.add_answer(
        encounter,
        topic="hopi",
        question="When did the headache start?",
        answer="Yesterday morning",
    )

    assert ans.id is not None
    assert ans.topic == "hopi"
    assert ans.answer == "Yesterday morning"


# ---------------------------------------------------------------------------
# Test 7: Update encounter status
# ---------------------------------------------------------------------------
def test_update_encounter_status(db):
    from medbot.db.repositories import EncounterRepository, PatientRepository
    from medbot.db.models import EncounterStatus

    p_repo = PatientRepository(db)
    e_repo = EncounterRepository(db)

    patient = p_repo.create(name="Test Patient")
    encounter = e_repo.create(patient_id=patient.id)

    e_repo.update_status(encounter, EncounterStatus.READY_FOR_DOCTOR)
    assert encounter.status == EncounterStatus.READY_FOR_DOCTOR
    assert encounter.completed_at is not None


# ---------------------------------------------------------------------------
# Test 8: Doctor queue returns waiting patients
# ---------------------------------------------------------------------------
def test_doctor_queue(db, clinic):
    from medbot.db.repositories import DoctorRepository, EncounterRepository, PatientRepository
    from medbot.db.models import EncounterStatus

    p_repo = PatientRepository(db)
    e_repo = EncounterRepository(db)
    d_repo = DoctorRepository(db)

    patient = p_repo.create(name="Queue Patient", age="45", sex="Male", clinic_id=clinic.id)
    encounter = e_repo.create(patient_id=patient.id, chief_complaint="Chest pain", clinic_id=clinic.id)
    e_repo.update_status(encounter, EncounterStatus.READY_FOR_DOCTOR)

    queue = d_repo.get_queue(clinic.id)
    assert any(e.chief_complaint == "Chest pain" for e in queue)


# ---------------------------------------------------------------------------
# Test 9: Doctor encounter overview
# ---------------------------------------------------------------------------
def test_doctor_encounter_overview(db, clinic):
    from medbot.db.repositories import DoctorRepository, EncounterRepository, PatientRepository
    from medbot.db.models import EncounterStatus

    p_repo = PatientRepository(db)
    e_repo = EncounterRepository(db)
    d_repo = DoctorRepository(db)

    patient = p_repo.create(name="Overview Patient", age="29", sex="Female", clinic_id=clinic.id)
    encounter = e_repo.create(patient_id=patient.id, chief_complaint="Abdominal pain", clinic_id=clinic.id)
    e_repo.update_status(encounter, EncounterStatus.READY_FOR_DOCTOR)

    overview = d_repo.get_encounter_overview(encounter.id, clinic.id)
    assert overview is not None
    assert overview.patient.name == "Overview Patient"
    assert overview.chief_complaint == "Abdominal pain"


# ---------------------------------------------------------------------------
# Test 10: Full patient API flow
# ---------------------------------------------------------------------------
def test_full_patient_flow(db, clinic):
    """
    Patient creates encounter
    → chief complaint is saved
    → messages are saved
    → encounter becomes READY_FOR_DOCTOR
    → doctor queue returns the patient
    → doctor opens patient
    → dashboard receives the correct data
    """
    from medbot.db.repositories import (
        DoctorRepository, EncounterRepository, PatientRepository, HistoryRepository
    )
    from medbot.db.models import EncounterStatus, MessageRole

    p_repo = PatientRepository(db)
    e_repo = EncounterRepository(db)
    d_repo = DoctorRepository(db)
    h_repo = HistoryRepository(db)

    # Step 1: Create patient and encounter
    patient = p_repo.create(name="Fatima Ali", age="38", sex="Female", height="162 cm", weight="65 kg", clinic_id=clinic.id)
    encounter = e_repo.create(
        patient_id=patient.id,
        session_id="test-flow-001",
        language="en",
        chief_complaint="Persistent cough",
        clinic_id=clinic.id,
    )
    e_repo.update_status(encounter, EncounterStatus.INTAKE_IN_PROGRESS)

    # Step 2: Add messages
    e_repo.add_message(encounter, MessageRole.ASSISTANT, "Hello! What brings you in today?")
    e_repo.add_message(encounter, MessageRole.PATIENT, "I've had a persistent cough for 2 weeks.")
    e_repo.add_message(encounter, MessageRole.ASSISTANT, "I'm sorry to hear that. Is there any fever?")
    e_repo.add_message(encounter, MessageRole.PATIENT, "Yes, mild fever in the evenings.")

    # Step 3: Save history state
    history_data = {
        "presenting_complaints": [{"complaint": "cough", "duration": "2 weeks"}],
        "hopi": {"onset": {"value": "2 weeks ago", "status": "PATIENT_REPORTED"}},
    }
    h_repo.save(encounter, history_data)
    e_repo.update_history(encounter, history_data)

    # Step 4: Complete encounter
    e_repo.update_report(encounter, {"summary": "2 weeks cough with evening fever"}, "## Report\nCough 2 weeks")
    e_repo.update_status(encounter, EncounterStatus.READY_FOR_DOCTOR)

    # Step 5: Doctor queue returns this patient
    queue = d_repo.get_queue(clinic.id)
    found = next((e for e in queue if e.session_id == "test-flow-001"), None)
    assert found is not None
    assert found.patient.name == "Fatima Ali"
    assert found.chief_complaint == "Persistent cough"
    assert found.status == EncounterStatus.READY_FOR_DOCTOR

    # Step 6: Doctor opens overview
    overview = d_repo.get_encounter_overview(encounter.id, clinic.id)
    assert overview is not None
    assert overview.patient.name == "Fatima Ali"
    assert overview.history_snapshot is not None
    assert overview.report_markdown is not None
    assert len(overview.messages) == 4

    # Step 7: History is accessible
    latest_history = h_repo.get_latest(encounter.id)
    assert latest_history is not None
    assert "presenting_complaints" in latest_history.data
