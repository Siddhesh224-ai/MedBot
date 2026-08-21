from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from medbot.db.models import RedFlagSeverity
from medbot.history_schema import HistoryState
from medbot.interview import Interview
from medbot.languages import LANGUAGES
from medbot.services.periodic_extraction import (
    PeriodicExtractionResult,
    PeriodicExtractionService,
    analyze_answer_batch,
)


QA = [
    {"question": "When did it start?", "answer": "Yesterday"},
    {"question": "How severe is it?", "answer": "Eight out of ten"},
    {"question": "Anything else?", "answer": "I briefly fainted"},
]


class FakeModels:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error

    def generate_content(self, **kwargs):
        if self.error:
            raise self.error
        return SimpleNamespace(text=json.dumps(self.payload), parsed=None)


def test_periodic_extraction_strict_json():
    payload = {
        "extracted_fields": {
            "hopi": {"severity": {"value": "8/10", "status": "PATIENT_REPORTED"}}
        },
        "red_flags": [{"description": "Patient reported a brief fainting episode", "severity": "URGENT"}],
        "additional_topics": [],
        "branch_exhausted": True,
    }
    service = PeriodicExtractionService(SimpleNamespace(models=FakeModels(payload)))
    result = service.extract(QA, HistoryState(), {"question_plan_index": 3})

    assert result.extracted_fields["hopi"]["severity"]["value"] == "8/10"
    assert result.red_flags[0].severity == RedFlagSeverity.URGENT

    with pytest.raises(ValidationError):
        PeriodicExtractionResult.model_validate({**payload, "diagnosis": "not allowed"})


def test_failed_extraction_call_raises_to_safe_boundary():
    service = PeriodicExtractionService(
        SimpleNamespace(models=FakeModels(error=RuntimeError("provider unavailable")))
    )
    with pytest.raises(RuntimeError, match="provider unavailable"):
        service.extract(QA, HistoryState(), {})


class FakeDB:
    def flush(self):
        pass


def test_red_flag_and_urgent_persistence(monkeypatch):
    extraction = PeriodicExtractionResult.model_validate({
        "extracted_fields": {
            "hopi": {"severity": {"value": "8/10", "status": "PATIENT_REPORTED"}}
        },
        "red_flags": [{"description": "Patient reported fainting", "severity": "URGENT"}],
        "additional_topics": [],
        "branch_exhausted": True,
    })
    saved_flags = []

    class FakeFlagRepo:
        def __init__(self, db):
            pass

        def add_detected(self, encounter, description, severity):
            saved_flags.append((encounter.id, description, severity))
            return SimpleNamespace(description=description, severity=severity)

    monkeypatch.setattr("medbot.services.periodic_extraction.PeriodicExtractionService.extract", lambda *args, **kwargs: extraction)
    monkeypatch.setattr("medbot.services.periodic_extraction.GuidelineVectorStore.get_chunks", lambda *args: [])
    monkeypatch.setattr("medbot.services.periodic_extraction.HistoryRepository.save", lambda *args: None)
    monkeypatch.setattr("medbot.services.periodic_extraction.RedFlagRepository", FakeFlagRepo)

    encounter = SimpleNamespace(
        id=10, question_plan=None, history_snapshot=None,
        answers_analyzed_count=0, ready_for_summary=False,
    )
    outcome = analyze_answer_batch(FakeDB(), encounter, QA, HistoryState(), {}, client=object())

    assert saved_flags == [(10, "Patient reported fainting", RedFlagSeverity.URGENT)]
    assert outcome.red_flags[0]["severity"] == "URGENT"
    assert encounter.history_snapshot["hopi"]["severity"]["value"] == "8/10"
    assert outcome.ready_for_summary is True


def test_additional_topics_append_questions(monkeypatch):
    extraction = PeriodicExtractionResult.model_validate({
        "extracted_fields": {},
        "red_flags": [],
        "additional_topics": ["fainting details"],
        "branch_exhausted": False,
    })
    appended = [{"topic": "fainting details", "question": "How long were you unconscious?", "priority": 7}]
    monkeypatch.setattr("medbot.services.periodic_extraction.PeriodicExtractionService.extract", lambda *args, **kwargs: extraction)
    monkeypatch.setattr("medbot.services.periodic_extraction.GuidelineVectorStore.get_chunks", lambda *args: [])
    monkeypatch.setattr("medbot.services.periodic_extraction.HistoryRepository.save", lambda *args: None)
    monkeypatch.setattr("medbot.services.periodic_extraction.append_additional_question_plan", lambda *args, **kwargs: appended)

    encounter = SimpleNamespace(
        id=11,
        question_plan=SimpleNamespace(guideline_chunk_ids=[]),
        history_snapshot=None, answers_analyzed_count=0, ready_for_summary=False,
    )
    outcome = analyze_answer_batch(FakeDB(), encounter, QA, HistoryState(), {}, client=object())

    assert outcome.appended_questions == appended
    assert outcome.ready_for_summary is False


class EmptyStreamModels:
    def generate_content_stream(self, **kwargs):
        return []


def test_interview_continues_when_periodic_handler_fails():
    interview = Interview(
        client=SimpleNamespace(models=EmptyStreamModels()),
        language=LANGUAGES["en"],
    )
    calls = []

    def fail_handler(_interview, pairs):
        calls.append(pairs)
        raise RuntimeError("temporary extraction failure")

    interview.periodic_analysis_handler = fail_handler
    interview.set_question_plan([
        {"topic": f"topic-{index}", "question": f"Question {index}?", "priority": index}
        for index in range(1, 6)
    ])

    for answer in ("one", "two", "three"):
        list(interview.reply(answer))

    assert interview.patient_turns == 3
    assert len(calls) == 1
    assert interview.question_plan_index == 3
    assert interview.finished is False
