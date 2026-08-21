"""Deterministic guidance for choosing the next interview topic."""

from __future__ import annotations

from .history_schema import FieldStatus, HistoryState


def next_question_guidance(state: HistoryState) -> str:
    """Rule-based clinical decision logic that analyzes the HistoryState and returns guidance for the LLM.

    Determines what to ask next, avoiding rigid questionnaires, and prioritizing
    relevant details.
    """
    # 1. Check if we have any presenting complaints
    if not state.presenting_complaints:
        return (
            "[System Guidance: Establish the patient's primary concern or reason for visit. "
            "Ask what has been bothering them or what they would like to address today.]"
        )

    # 2. Check if we need to explore HOPI details for presenting complaints
    hopi = state.hopi
    missing_hopi = []
    if hopi.onset.status == FieldStatus.NOT_ASKED:
        missing_hopi.append("onset (when it started)")
    if hopi.site.status == FieldStatus.NOT_ASKED:
        missing_hopi.append("site/location (where it is)")
    if hopi.character.status == FieldStatus.NOT_ASKED:
        missing_hopi.append("character/quality (what it feels like)")
    if hopi.severity.status == FieldStatus.NOT_ASKED:
        missing_hopi.append("severity rating (out of 10)")
    if hopi.aggravating_factors.status == FieldStatus.NOT_ASKED or hopi.relieving_factors.status == FieldStatus.NOT_ASKED:
        missing_hopi.append("what makes it better or worse")

    if missing_hopi:
        guidance_items = ", ".join(missing_hopi)
        return (
            f"[System Guidance: Explore characteristics of the main concern: {guidance_items}. "
            "Ask a short, easy question. You may combine/club closely related details naturally "
            "(e.g., asking when and where the pain is together). Avoid mechanical questionnaire style.]"
        )

    # 3. Check Allergies and Medications (critical safety info)
    th = state.treatment_history
    if th.drug_allergies.status == FieldStatus.NOT_ASKED:
        return (
            "[System Guidance: Ask a single, short question verifying drug allergies or other allergies. "
            "Do not repeat if already answered.]"
        )

    if th.current_medications == [] and th.recent_treatments.status == FieldStatus.NOT_ASKED:
        return (
            "[System Guidance: Ask a single, short question verifying regular medications or recent treatments, "
            "including names and doses. Keep the question simple and easy to understand.]"
        )

    # 4. Check Past History
    ph = state.past_history
    if ph.similar_illness_in_past.status == FieldStatus.NOT_ASKED:
        return (
            "[System Guidance: Ask a short question if they have ever experienced a similar problem in the past.]"
        )

    if ph.previous_surgeries.status == FieldStatus.NOT_ASKED or ph.previous_hospitalizations.status == FieldStatus.NOT_ASKED:
        return (
            "[System Guidance: Ask a short question if they have ever had any previous surgeries or hospitalizations. "
            "You may combine these naturally.]"
        )

    # 5. Check Menstrual & Obstetric History (if applicable)
    sex_val = (state.demographics.sex.value or "").strip().lower()
    age_val = (state.demographics.age.value or "").strip().lower()

    # Determine applicability of Menstrual / Obstetric history
    # Standard: Female, or if not specified but menstrual history not confirmed not-applicable.
    is_female = sex_val in ("female", "f")
    # If male, we set statuses to NOT_APPLICABLE programmatically
    if sex_val in ("male", "m"):
        state.menstrual_history.age_at_menarche.status = FieldStatus.NOT_APPLICABLE
        state.menstrual_history.lmp.status = FieldStatus.NOT_APPLICABLE
        state.obstetric_history.number_of_pregnancies.status = FieldStatus.NOT_APPLICABLE

    if is_female:
        mh = state.menstrual_history
        if mh.lmp.status == FieldStatus.NOT_ASKED:
            return (
                "[System Guidance: Ask a short, sensitive question about her last menstrual period (LMP) or cycle pattern. "
                "Keep it simple.]"
            )

        oh = state.obstetric_history
        if oh.number_of_pregnancies.status == FieldStatus.NOT_ASKED:
            return (
                "[System Guidance: Ask a short, sensitive question if she has ever been pregnant or has any children. "
                "Do not interrogate extensively.]"
            )

    # 6. Check Family History
    fh = state.family_history
    if fh.similar_illness.status == FieldStatus.NOT_ASKED:
        return (
            "[System Guidance: Ask a short question if anyone in their family has experienced a similar condition.]"
        )
    if fh.chronic_diseases.hypertension.status == FieldStatus.NOT_ASKED:
        return (
            "[System Guidance: Ask if chronic conditions like high blood pressure, diabetes, or heart disease run in the family. "
            "Keep the question brief and simple.]"
        )

    # 7. Check Personal & Social History (smoking, alcohol, occupation)
    p_hist = state.personal_history
    if p_hist.smoking.status.status == FieldStatus.NOT_ASKED:
        return (
            "[System Guidance: Ask a single, conversational question combining smoking and alcohol habits (e.g. if they smoke or drink alcohol).]"
        )

    # 8. All key items have been asked
    return (
        "[System Guidance: You have collected all necessary history sections. "
        "Read back a brief summary of the patient's story in a few plain sentences. "
        "Ask if it is correct or if they want to make any corrections. "
        "Once they confirm, thank them and call the complete_intake tool.]"
    )
