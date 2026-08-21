"""Tests for deterministic interview state and control behavior."""

from unittest.mock import MagicMock

import pytest

from medbot.history_schema import FieldStatus, HistoryState
from medbot.interview import Interview
from medbot.languages import LANGUAGES


@pytest.fixture
def mock_client():
    return MagicMock()


def test_demographics_prepopulation(mock_client):
    interview = Interview(
        client=mock_client,
        language=LANGUAGES["en"],
        patient_name="Asha Rao",
        patient_sex="Female",
        patient_age="34",
        patient_height="165 cm",
        patient_weight="60 kg",
    )

    demographics = interview.history_state.demographics
    assert demographics.name.value == "Asha Rao"
    assert demographics.name.status == FieldStatus.PATIENT_REPORTED
    assert demographics.sex.value == "Female"
    assert demographics.sex.status == FieldStatus.PATIENT_REPORTED
    assert demographics.age.value == "34"
    assert demographics.age.status == FieldStatus.PATIENT_REPORTED
    assert demographics.height.value == "165 cm"
    assert demographics.height.status == FieldStatus.PATIENT_REPORTED
    assert demographics.weight.value == "60 kg"
    assert demographics.weight.status == FieldStatus.PATIENT_REPORTED


def test_missing_information_is_not_interpreted_as_absent():
    state = HistoryState()

    assert state.past_history.similar_illness_in_past.status == FieldStatus.NOT_ASKED
    assert state.past_history.similar_illness_in_past.value is None
    assert state.treatment_history.drug_allergies.status == FieldStatus.NOT_ASKED
    assert state.treatment_history.drug_allergies.value is None


def test_upload_report_stage_direction(mock_client):
    interview = Interview(client=mock_client, language=LANGUAGES["en"])

    list(interview.note_uploads(["blood test (report.pdf)"]))

    last_content = interview.contents[-1]
    assert last_content.role == "user"
    assert "attached" in last_content.parts[0].text
    assert "blood test (report.pdf)" in last_content.parts[0].text


def test_conversation_max_turns(mock_client):
    interview = Interview(client=mock_client, language=LANGUAGES["en"])
    interview.patient_turns = 39

    list(interview.reply("My head still hurts"))

    assert any(
        "reached its length limit" in part.text
        for content in interview.contents
        for part in content.parts
        if part.text
    )


def test_complete_intake_tool_calling(mock_client):
    interview = Interview(client=mock_client, language=LANGUAGES["en"])
    call = MagicMock(name="complete_intake_call")
    call.name = "complete_intake"
    call.args = {"reason": "Patient confirmed summary."}

    _, ends = interview._handle_call(call)

    assert ends is True
    assert interview.finished is True
    assert interview.finished_reason == "Patient confirmed summary."
