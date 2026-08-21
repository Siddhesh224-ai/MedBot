"""Deterministic, provenance-preserving projection for the clinician UI."""

from __future__ import annotations

from typing import Any

from ..history_schema import FieldStatus, HistoryState, PatientStringField

REPORTED = {FieldStatus.PATIENT_REPORTED, FieldStatus.CONFIRMED}


def _value(field: PatientStringField) -> str | None:
    if field.status in REPORTED and field.value:
        return str(field.value)
    if field.status == FieldStatus.UNKNOWN:
        return "Patient does not know"
    if field.status == FieldStatus.DECLINED:
        return "Patient declined"
    return None


def _item(label: str, field: PatientStringField) -> dict[str, str] | None:
    value = _value(field)
    if not value:
        return None
    return {"label": label, "value": value, "source": field.status.value}


def build_doctor_handoff(
    history_data: dict[str, Any] | None,
    red_flags: list[Any],
    chief_complaint: str | None,
) -> dict[str, Any]:
    history = HistoryState.model_validate(history_data or {})
    hopi = history.hopi

    complaint = chief_complaint or ", ".join(
        item.complaint for item in history.presenting_complaints if item.complaint
    ) or _value(hopi.narrative) or "Chief complaint not recorded"

    facts = [
        _item("Onset", hopi.onset),
        _item("Duration", hopi.duration),
        _item("Progression", hopi.progression),
        _item("Location", hopi.site),
        _item("Character", hopi.character),
        _item("Severity", hopi.severity),
        _item("Pattern", hopi.frequency),
        _item("Worse with", hopi.aggravating_factors),
        _item("Better with", hopi.relieving_factors),
        _item("Associated symptoms", hopi.associated_symptoms),
        _item("Other relevant detail", hopi.relevant_details),
        _item("Already tried", history.treatment_history.recent_treatments),
    ]

    attention = [{
        "kind": "red_flag",
        "severity": getattr(getattr(flag, "severity", None), "value", None)
        or str(getattr(flag, "severity", "INFO")),
        "text": flag.description,
        "source": "PATIENT_REPORTED",
    } for flag in red_flags]
    allergy = _value(history.treatment_history.drug_allergies)
    if allergy:
        attention.insert(0, {
            "kind": "allergy",
            "severity": "ATTENTION",
            "text": allergy,
            "source": history.treatment_history.drug_allergies.status.value,
        })

    timeline: list[dict[str, str]] = []
    onset = _value(hopi.onset)
    duration = _value(hopi.duration)
    if onset or duration:
        timeline.append({
            "when": onset or duration or "Reported onset",
            "event": f"Patient reports {complaint}",
            "source": "PATIENT_REPORTED",
        })
    progression = _value(hopi.progression)
    if progression:
        timeline.append({"when": "Since onset", "event": progression, "source": hopi.progression.status.value})
    tried = _value(history.treatment_history.recent_treatments)
    if tried:
        timeline.append({"when": "Before consultation", "event": tried, "source": history.treatment_history.recent_treatments.status.value})

    required = [
        ("When did the problem start?", hopi.onset),
        ("How long has it been present?", hopi.duration),
        ("How severe is it?", hopi.severity),
        ("Are there any drug allergies?", history.treatment_history.drug_allergies),
    ]
    open_questions = [question for question, field in required if field.status == FieldStatus.NOT_ASKED]
    if not history.treatment_history.current_medications and history.treatment_history.recent_treatments.status == FieldStatus.NOT_ASKED:
        open_questions.append("What medicines or supplements is the patient currently taking?")

    medications = [{
        "name": item.name,
        "dose": item.dose,
        "frequency": item.frequency,
        "duration": item.duration,
        "reason": item.reason_if_known,
        "source": item.status.value,
    } for item in history.treatment_history.current_medications if item.name]

    return {
        "chief_complaint": complaint,
        "facts": [item for item in facts if item],
        "attention_items": attention,
        "timeline": timeline,
        "open_questions": open_questions,
        "medications": medications,
        "allergies": {
            "drug": allergy,
            "other": _value(history.treatment_history.other_known_allergies),
        },
    }
