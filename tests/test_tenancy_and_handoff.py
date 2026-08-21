from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from medbot.auth import (
    decrypt_token,
    hash_password,
    set_clinic_qr,
    verify_password,
    verify_visit,
)
from medbot.db.repositories import DoctorRepository
from medbot.history_schema import FieldStatus, HistoryState
from medbot.services.doctor_handoff import build_doctor_handoff


@pytest.fixture(autouse=True)
def auth_secret(monkeypatch):
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-that-is-longer-than-thirty-two-characters")


def test_passwords_use_argon2_and_verify():
    encoded = hash_password("a sufficiently long test password")

    assert encoded.startswith("$argon2id$")
    assert verify_password(encoded, "a sufficiently long test password") is True
    assert verify_password(encoded, "wrong password") is False


def test_qr_rotation_replaces_token_and_keeps_it_decryptable():
    clinic = SimpleNamespace(qr_token_hash="", qr_token_encrypted="", qr_rotated_at=None)

    first = set_clinic_qr(clinic)
    first_hash = clinic.qr_token_hash
    second = set_clinic_qr(clinic)

    assert first != second
    assert first_hash != clinic.qr_token_hash
    assert decrypt_token(clinic.qr_token_encrypted) == second


def test_patient_visit_token_cannot_open_another_encounter(monkeypatch):
    from medbot import auth

    token = "visit-token"
    encounter = SimpleNamespace(
        patient_access_token_hash=auth._digest(token),
        patient_access_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    verify_visit(SimpleNamespace(cookies={auth.VISIT_COOKIE: token}), encounter)

    with pytest.raises(HTTPException) as failure:
        verify_visit(SimpleNamespace(cookies={auth.VISIT_COOKIE: "another-token"}), encounter)
    assert failure.value.status_code == 404


def test_doctor_repository_queries_are_clinic_scoped():
    db = MagicMock()
    db.scalars.return_value.unique.return_value = []

    DoctorRepository(db).get_queue(clinic_id=17)

    statement = str(db.scalars.call_args.args[0])
    assert "encounters.clinic_id" in statement


def test_handoff_is_compact_and_does_not_turn_missing_fields_into_negatives():
    history = HistoryState()
    history.hopi.onset.value = "Yesterday morning"
    history.hopi.onset.status = FieldStatus.PATIENT_REPORTED
    history.hopi.severity.value = "7/10"
    history.hopi.severity.status = FieldStatus.CONFIRMED
    history.treatment_history.drug_allergies.value = "Penicillin caused a rash"
    history.treatment_history.drug_allergies.status = FieldStatus.PATIENT_REPORTED

    handoff = build_doctor_handoff(history.model_dump(mode="json"), [], "Headache")

    assert handoff["chief_complaint"] == "Headache"
    assert {item["label"] for item in handoff["facts"]} == {"Onset", "Severity"}
    assert handoff["attention_items"][0]["kind"] == "allergy"
    assert all("absent" not in item["value"].lower() for item in handoff["facts"])
    assert "Are there any drug allergies?" not in handoff["open_questions"]
