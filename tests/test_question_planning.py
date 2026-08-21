from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pymupdf
import pytest
from pydantic import ValidationError

from medbot.services.ingestor import extract_guideline_chunks
from medbot.services.question_planner import (
    QuestionPlanPayload,
    create_question_plan_for_encounter,
)
from medbot.services.rag_service import RAGService
from medbot.services.vector_store import GuidelineVectorStore
from medbot.interview import Interview
from medbot.languages import LANGUAGES


class FakeEmbedder:
    def __init__(self):
        self.query = None

    def embed_query(self, query):
        self.query = query
        return [0.25, 0.75]


class FakeVectorStore:
    def __init__(self):
        self.embedding = None
        self.top_k = None

    def similarity_search(self, embedding, top_k):
        self.embedding = embedding
        self.top_k = top_k
        return [{
            "id": 7, "content": "Ask about onset and associated symptoms.",
            "title": "History guideline", "guideline_version": "2026.1",
            "page_number": 2, "section": "History",
        }]


def test_pdf_ingestion_preserves_page_and_section(tmp_path):
    path = tmp_path / "guideline-v1.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "HISTORY QUESTIONS\nAsk when symptoms started.\n" * 30)
    pdf.save(path)
    pdf.close()

    chunks, page_count = extract_guideline_chunks(path)

    assert page_count == 1
    assert chunks
    assert all(chunk.page_number == 1 for chunk in chunks)
    assert chunks[0].section == "HISTORY QUESTIONS"
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


def test_retrieval_embeds_query_and_returns_metadata():
    embedder = FakeEmbedder()
    store = FakeVectorStore()
    service = RAGService(db=None, embedder=embedder, vector_store=store)

    results = service.retrieve("persistent cough", top_k=3)

    assert embedder.query == "persistent cough"
    assert store.embedding == [0.25, 0.75]
    assert store.top_k == 3
    assert results[0]["guideline_version"] == "2026.1"
    assert results[0]["page_number"] == 2


def test_vector_retrieval_searches_all_ivfflat_lists():
    db = MagicMock()
    query_result = MagicMock()
    query_result.all.return_value = []
    db.execute.side_effect = [MagicMock(), query_result]

    results = GuidelineVectorStore(db).similarity_search([0.25, 0.75], top_k=3)

    assert results == []
    first_statement = str(db.execute.call_args_list[0].args[0])
    assert first_statement == "SET LOCAL ivfflat.probes = 100"


def test_question_plan_validation_is_strict():
    with pytest.raises(ValidationError):
        QuestionPlanPayload.model_validate({
            "complaint_category": "pain",
            "questions": [{
                "topic": "onset", "question": "When did it start?",
                "priority": 1, "diagnosis": "not allowed",
            }],
        })

    with pytest.raises(ValidationError):
        QuestionPlanPayload.model_validate({
            "complaint_category": "pain",
            "questions": [
                {"topic": "onset", "question": "When?", "priority": 1},
                {"topic": "site", "question": "Where?", "priority": 1},
            ],
        })


class FakeModels:
    def generate_content(self, **kwargs):
        return SimpleNamespace(text=json.dumps({
            "complaint_category": "Respiratory symptom",
            "questions": [
                {"topic": "onset", "question": "When did the cough start?", "priority": 1},
                {"topic": "associated symptoms", "question": "What else happens with it?", "priority": 2},
            ],
        }), parsed=None)


class FakeDB:
    def __init__(self):
        self.added = []

    def add(self, value):
        self.added.append(value)

    def flush(self):
        for value in self.added:
            if getattr(value, "id", None) is None:
                value.id = 99


def test_encounter_integration_saves_one_plan(monkeypatch):
    chunks = [{
        "id": 11, "content": "Ask onset and associated symptoms.",
        "title": "Respiratory guideline", "guideline_version": "1.0",
        "page_number": 4, "section": "History",
    }]
    monkeypatch.setattr(
        "medbot.services.question_planner.retrieve_guidelines",
        lambda *args, **kwargs: chunks,
    )
    encounter = SimpleNamespace(id=5, chief_complaint="cough", question_plan=None)
    db = FakeDB()
    client = SimpleNamespace(models=FakeModels())

    plan = create_question_plan_for_encounter(db, encounter, client=client)

    assert plan.encounter_id == 5
    assert plan.guideline_chunk_ids == [11]
    assert plan.questions[0]["question"] == "When did the cough start?"
    assert len(db.added) == 1


def test_interview_consumes_saved_plan_without_replanning():
    interview = Interview(client=object(), language=LANGUAGES["en"])
    interview.set_question_plan([
        {"topic": "site", "question": "Where do you feel it?", "priority": 2},
        {"topic": "onset", "question": "When did it start?", "priority": 1},
    ])

    first = interview._next_question_guidance()
    second = interview._next_question_guidance()

    assert "When did it start?" in first
    assert "Where do you feel it?" in second
    assert interview.question_plan_index == 2
