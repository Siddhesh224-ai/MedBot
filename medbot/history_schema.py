"""Pydantic schemas for the structured Patient History taking.

Contains all sections (Informant, Demographics, HOPI, etc.) with explicit field
status representation to prevent LLM hallucination and track provenance.
"""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class FieldStatus(str, Enum):
    NOT_ASKED = "NOT_ASKED"
    ASKED = "ASKED"
    PATIENT_REPORTED = "PATIENT_REPORTED"
    CONFIRMED = "CONFIRMED"
    UNKNOWN = "UNKNOWN"
    DECLINED = "DECLINED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class PatientStringField(BaseModel):
    value: str | None = None
    status: FieldStatus = FieldStatus.NOT_ASKED
    source: str = "patient"


class PatientBooleanField(BaseModel):
    value: bool | None = None
    status: FieldStatus = FieldStatus.NOT_ASKED
    source: str = "patient"


class InformantSection(BaseModel):
    informant: PatientStringField = Field(default_factory=PatientStringField)
    relation_to_patient: PatientStringField = Field(default_factory=PatientStringField)


class DemographicsSection(BaseModel):
    name: PatientStringField = Field(default_factory=PatientStringField)
    age: PatientStringField = Field(default_factory=PatientStringField)
    sex: PatientStringField = Field(default_factory=PatientStringField)
    religion: PatientStringField = Field(default_factory=PatientStringField)
    marital_status: PatientStringField = Field(default_factory=PatientStringField)
    address: PatientStringField = Field(default_factory=PatientStringField)
    height: PatientStringField = Field(default_factory=PatientStringField)
    weight: PatientStringField = Field(default_factory=PatientStringField)


class PresentingComplaint(BaseModel):
    complaint: str = ""
    duration: str | None = None
    duration_unit: str | None = None
    original_patient_wording: str | None = None
    status: FieldStatus = FieldStatus.NOT_ASKED


class HopiSection(BaseModel):
    narrative: PatientStringField = Field(default_factory=PatientStringField)
    onset: PatientStringField = Field(default_factory=PatientStringField)
    duration: PatientStringField = Field(default_factory=PatientStringField)
    progression: PatientStringField = Field(default_factory=PatientStringField)
    site: PatientStringField = Field(default_factory=PatientStringField)
    character: PatientStringField = Field(default_factory=PatientStringField)
    severity: PatientStringField = Field(default_factory=PatientStringField)
    frequency: PatientStringField = Field(default_factory=PatientStringField)
    aggravating_factors: PatientStringField = Field(default_factory=PatientStringField)
    relieving_factors: PatientStringField = Field(default_factory=PatientStringField)
    associated_symptoms: PatientStringField = Field(default_factory=PatientStringField)
    relevant_details: PatientStringField = Field(default_factory=PatientStringField)


class RosFinding(BaseModel):
    system: str = ""
    finding: str = ""
    patient_report: str = ""  # "present", "absent", "not discussed"
    status: FieldStatus = FieldStatus.NOT_ASKED


class ReviewOfSystemsSection(BaseModel):
    relevant_findings: list[RosFinding] = Field(default_factory=list)


class PastHistorySection(BaseModel):
    similar_illness_in_past: PatientStringField = Field(default_factory=PatientStringField)
    previous_hospitalizations: PatientStringField = Field(default_factory=PatientStringField)
    previous_surgeries: PatientStringField = Field(default_factory=PatientStringField)
    other_relevant_past_illnesses: PatientStringField = Field(default_factory=PatientStringField)


class MedicationDetail(BaseModel):
    name: str = ""
    dose: str | None = None
    frequency: str | None = None
    duration: str | None = None
    reason_if_known: str | None = None
    status: FieldStatus = FieldStatus.NOT_ASKED


class TreatmentHistorySection(BaseModel):
    current_medications: list[MedicationDetail] = Field(default_factory=list)
    previous_medications: list[MedicationDetail] = Field(default_factory=list)
    recent_treatments: PatientStringField = Field(default_factory=PatientStringField)
    drug_allergies: PatientStringField = Field(default_factory=PatientStringField)
    other_known_allergies: PatientStringField = Field(default_factory=PatientStringField)


class ChronicDiseases(BaseModel):
    hypertension: PatientStringField = Field(default_factory=PatientStringField)
    cardiovascular_disease: PatientStringField = Field(default_factory=PatientStringField)
    ischemic_heart_disease: PatientStringField = Field(default_factory=PatientStringField)
    diabetes: PatientStringField = Field(default_factory=PatientStringField)
    tuberculosis: PatientStringField = Field(default_factory=PatientStringField)
    other: PatientStringField = Field(default_factory=PatientStringField)


class FamilyDeath(BaseModel):
    age: str = ""
    cause: str = ""


class FamilyHistorySection(BaseModel):
    similar_illness: PatientStringField = Field(default_factory=PatientStringField)
    chronic_diseases: ChronicDiseases = Field(default_factory=ChronicDiseases)
    consanguinity: PatientStringField = Field(default_factory=PatientStringField)
    hereditary_conditions: PatientStringField = Field(default_factory=PatientStringField)
    family_deaths: list[FamilyDeath] = Field(default_factory=list)
    other_relevant_history: PatientStringField = Field(default_factory=PatientStringField)


class OccupationalHistorySection(BaseModel):
    current_occupation: PatientStringField = Field(default_factory=PatientStringField)
    previous_occupation: PatientStringField = Field(default_factory=PatientStringField)
    relevant_exposures: PatientStringField = Field(default_factory=PatientStringField)
    workplace_factors: PatientStringField = Field(default_factory=PatientStringField)


class DietaryHistorySection(BaseModel):
    general_diet: PatientStringField = Field(default_factory=PatientStringField)
    relevant_dietary_patterns: PatientStringField = Field(default_factory=PatientStringField)
    recent_changes: PatientStringField = Field(default_factory=PatientStringField)
    other_relevant_details: PatientStringField = Field(default_factory=PatientStringField)


class HabitsDetail(BaseModel):
    status: PatientStringField = Field(default_factory=PatientStringField)  # active, former, never
    amount: PatientStringField = Field(default_factory=PatientStringField)
    frequency: PatientStringField = Field(default_factory=PatientStringField)
    duration: PatientStringField = Field(default_factory=PatientStringField)


class PersonalHistorySection(BaseModel):
    smoking: HabitsDetail = Field(default_factory=HabitsDetail)
    alcohol: HabitsDetail = Field(default_factory=HabitsDetail)
    sexual_history: PatientStringField = Field(default_factory=PatientStringField)
    bowel_habits: PatientStringField = Field(default_factory=PatientStringField)
    urinary_habits: PatientStringField = Field(default_factory=PatientStringField)
    other_relevant_information: PatientStringField = Field(default_factory=PatientStringField)


class MenstrualPattern(BaseModel):
    cycle_length: PatientStringField = Field(default_factory=PatientStringField)
    duration_of_flow: PatientStringField = Field(default_factory=PatientStringField)
    amount_of_flow: PatientStringField = Field(default_factory=PatientStringField)
    dysmenorrhea: PatientStringField = Field(default_factory=PatientStringField)
    intermenstrual_bleeding: PatientStringField = Field(default_factory=PatientStringField)


class MenstrualHistorySection(BaseModel):
    age_at_menarche: PatientStringField = Field(default_factory=PatientStringField)
    lmp: PatientStringField = Field(default_factory=PatientStringField)
    menstrual_pattern: MenstrualPattern = Field(default_factory=MenstrualPattern)
    age_at_menopause: PatientStringField = Field(default_factory=PatientStringField)
    menopausal_symptoms: PatientStringField = Field(default_factory=PatientStringField)
    contraception_use: PatientStringField = Field(default_factory=PatientStringField)


class PregnancyDetail(BaseModel):
    outcome: str = ""
    gestational_age: str = ""
    full_term_or_preterm: str = ""
    mode_of_delivery: str = ""
    maternal_complications: str = ""
    neonatal_complications: str = ""


class ObstetricHistorySection(BaseModel):
    number_of_pregnancies: PatientStringField = Field(default_factory=PatientStringField)
    pregnancies: list[PregnancyDetail] = Field(default_factory=list)


class SocialHistorySection(BaseModel):
    home_environment: PatientStringField = Field(default_factory=PatientStringField)
    workplace_environment: PatientStringField = Field(default_factory=PatientStringField)
    relevant_environmental_exposures: PatientStringField = Field(default_factory=PatientStringField)
    travel_history: PatientStringField = Field(default_factory=PatientStringField)
    sexual_history_if_relevant: PatientStringField = Field(default_factory=PatientStringField)
    pets: PatientStringField = Field(default_factory=PatientStringField)
    other_relevant_information: PatientStringField = Field(default_factory=PatientStringField)


class HistoryState(BaseModel):
    informant: InformantSection = Field(default_factory=InformantSection)
    demographics: DemographicsSection = Field(default_factory=DemographicsSection)
    presenting_complaints: list[PresentingComplaint] = Field(default_factory=list)
    hopi: HopiSection = Field(default_factory=HopiSection)
    review_of_systems: ReviewOfSystemsSection = Field(default_factory=ReviewOfSystemsSection)
    past_history: PastHistorySection = Field(default_factory=PastHistorySection)
    treatment_history: TreatmentHistorySection = Field(default_factory=TreatmentHistorySection)
    family_history: FamilyHistorySection = Field(default_factory=FamilyHistorySection)
    occupational_history: OccupationalHistorySection = Field(default_factory=OccupationalHistorySection)
    dietary_history: DietaryHistorySection = Field(default_factory=DietaryHistorySection)
    personal_history: PersonalHistorySection = Field(default_factory=PersonalHistorySection)
    menstrual_history: MenstrualHistorySection = Field(default_factory=MenstrualHistorySection)
    obstetric_history: ObstetricHistorySection = Field(default_factory=ObstetricHistorySection)
    social_history: SocialHistorySection = Field(default_factory=SocialHistorySection)
