from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from medbot.history_schema import HistoryState
from medbot.services.soap_generator import (
    SOAPGenerationService,
    SOAPSummaryPayload,
    generate_and_store_soap,
)
from medbot.services.structured_output import gemini_json_schema


SOAP_DATA = {
    "subjective": "Patient reports cough for two weeks with evening fever.",
    "objective": "",
    "assessment_notes": "Persistent patient-reported respiratory symptoms for clinician review.",
    "plan_notes": "Medication and allergy history remain to be confirmed.",
}


class FakeModels:
    def generate_content(self, **kwargs):
        return SimpleNamespace(text=json.dumps(SOAP_DATA), parsed=None)


def test_soap_generation_and_validation():
    service = SOAPGenerationService(SimpleNamespace(models=FakeModels()))
    report = service.generate(HistoryState(), [], "PATIENT: I have had a cough.")

    assert report.objective == ""
    assert report.subjective.startswith("Patient reports")
    with pytest.raises(ValidationError):
        SOAPSummaryPayload.model_validate({**SOAP_DATA, "diagnosis": "not allowed"})


def test_provider_schema_removes_unsupported_additional_properties():
    schema = gemini_json_schema(SOAPSummaryPayload)

    assert "additionalProperties" not in json.dumps(schema)
    with pytest.raises(ValidationError):
        SOAPSummaryPayload.model_validate({**SOAP_DATA, "diagnosis": "not allowed"})


class FakeSOAPRepository:
    saved = None

    def __init__(self, db):
        pass

    def get(self, encounter_id):
        return None

    def save(self, encounter, data):
        self.__class__.saved = data
        return SimpleNamespace(encounter_id=encounter.id, **data)


def test_soap_persistence(monkeypatch):
    monkeypatch.setattr("medbot.services.soap_generator.SOAPReportRepository", FakeSOAPRepository)
    monkeypatch.setattr("medbot.services.soap_generator.RedFlagRepository.list_for_encounter", lambda *args: [])
    monkeypatch.setattr("medbot.services.soap_generator.SOAPGenerationService.generate", lambda *args, **kwargs: SOAPSummaryPayload(**SOAP_DATA))
    encounter = SimpleNamespace(id=4, history_snapshot=HistoryState().model_dump(mode="json"))

    report = generate_and_store_soap(object(), encounter, client=object(), transcript="PATIENT: cough")

    assert report.encounter_id == 4
    assert FakeSOAPRepository.saved == SOAP_DATA


def test_summary_failure_keeps_structured_history(monkeypatch):
    from fastapi import Response
    from medbot.db.models import EncounterStatus
    from medbot.db.routes import patient as patient_routes

    history = HistoryState().model_dump(mode="json")
    encounter = SimpleNamespace(id=8, history_snapshot=history, status=EncounterStatus.INTAKE_IN_PROGRESS)

    class FakeEncounterRepo:
        def __init__(self, db):
            pass

        def get(self, encounter_id):
            return encounter

        def update_status(self, item, status):
            item.status = status

    class FakeDB:
        def rollback(self):
            pass
        def commit(self):
            pass

    monkeypatch.setattr(patient_routes, "EncounterRepository", FakeEncounterRepo)
    monkeypatch.setattr(patient_routes, "verify_visit", lambda *args: None)
    monkeypatch.setattr(
        "medbot.services.soap_generator.generate_and_store_soap",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("LLM unavailable")),
    )

    response = Response()
    result = patient_routes.generate_summary(8, response, object(), FakeDB())

    assert response.status_code == 202
    assert result.status == "pending"
    assert encounter.status == EncounterStatus.SUMMARY_PENDING
    assert encounter.history_snapshot == history
