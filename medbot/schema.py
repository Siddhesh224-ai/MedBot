"""The shape of the doctor's report.

This is deliberately a flat, plain-language structure. Every field is required
so the extraction step can never quietly drop a section — when something was not
covered in the conversation the model writes the ``NOT_DISCUSSED`` marker, which
is far more useful to a doctor than a missing key.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

NOT_DISCUSSED = "Not discussed"


class Symptom(BaseModel):
    """One problem, described the way a clinician thinks about it."""

    problem: str = Field(description="The symptom in plain words, e.g. 'burning chest pain'.")
    where_in_the_body: str = Field(description="Location, and whether it spreads anywhere.")
    when_it_started: str = Field(description="Onset, as concretely as the patient could say.")
    how_it_has_changed: str = Field(description="Better, worse, or the same since it started.")
    pattern: str = Field(description="Constant, or comes and goes; how long each episode lasts.")
    severity_out_of_10: str = Field(description="Patient's own 0-10 rating, or their words.")
    makes_it_worse: str = Field(description="Triggers or aggravating factors.")
    makes_it_better: str = Field(description="Anything that relieves it.")
    other_symptoms_with_it: str = Field(description="Associated symptoms the patient linked to this.")


class Medication(BaseModel):
    name: str = Field(description="Drug or supplement name as the patient said it.")
    dose_and_frequency: str = Field(description="How much and how often, if known.")
    reason: str = Field(description="What the patient takes it for.")


class Investigation(BaseModel):
    """A test the patient says has already been done.

    Everything here is the patient's account of it. The attached file, if there
    is one, is the primary source — this is only what they remember being told.
    """

    test: str = Field(description="What was done, as the patient named it: 'blood test', 'MRI of the knee'.")
    when: str = Field(description="Roughly when it was done.")
    where: str = Field(description="Which lab, hospital or clinic, if the patient said.")
    result_in_patients_words: str = Field(
        description="What the patient was told the result was, in their words. "
        f"'{NOT_DISCUSSED}' if they did not know or did not say."
    )
    report_available: str = Field(
        description="Whether the patient has the report: attached during the interview, "
        "has it but did not attach it, or does not have it."
    )


class DoctorReport(BaseModel):
    """A pre-appointment summary a doctor can read in under a minute."""

    # Header
    patient_name: str
    age_and_sex: str
    interview_language: str = Field(description="Language the patient was interviewed in.")

    # The 30-second read
    one_line_summary: str = Field(
        description="Single sentence a doctor could read while walking in, e.g. "
        "'42F, 3 days of right-sided abdominal pain, worse after meals, no fever.'"
    )

    # The detail
    main_concern_in_patients_words: str = Field(
        description="Direct quote of what the patient said is bothering them. Keep their own "
        "wording; if the interview was not in the report language, give the original "
        "followed by a translation in square brackets."
    )
    symptoms: list[Symptom]
    timeline: str = Field(description="How events unfolded, oldest first, in one short paragraph.")
    already_tried: str = Field(description="Treatments, remedies or visits already attempted, and whether they helped.")
    tests_already_done: list[Investigation] = Field(
        description="Tests, scans and lab work the patient says have already been done for "
        "this problem. Empty list if none were mentioned."
    )

    # Background
    relevant_medical_history: str = Field(description="Past conditions, surgeries, hospital stays.")
    current_medications: list[Medication]
    allergies: str
    family_history: str
    lifestyle_and_social: str = Field(
        description="Smoking, alcohol, occupation, living situation, recent travel — only what was mentioned."
    )

    # For the consultation itself
    patient_questions_for_doctor: str = Field(
        description="What the patient said they want to ask or understand."
    )
    information_gaps: str = Field(
        description="What could not be established in the interview and is worth asking in person."
    )
