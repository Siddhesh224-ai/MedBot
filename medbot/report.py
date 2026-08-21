"""Turn a finished history state into the doctor's report."""

from __future__ import annotations

from datetime import datetime, timezone
from .history_schema import HistoryState, FieldStatus
from .interview import Interview
from .languages import Language

DISCLAIMER = (
    "Collected by an automated intake assistant from the patient's own account. "
    "Not a clinical assessment, not verified, and contains no diagnosis."
)


def generate(
    client,
    interview: Interview,
    report_language: Language,
    patient_name: str | None = None,
) -> HistoryState:
    """Return the final structured HistoryState from the interview.

    Since the HistoryState is incrementally updated during the conversation,
    we can return it directly.
    """
    return interview.history_state


def _val(field_obj, default="Not discussed") -> str:
    """Format field value or default if not reported."""
    if not field_obj or field_obj.status == FieldStatus.NOT_ASKED:
        return default
    if field_obj.status == FieldStatus.UNKNOWN:
        return "Unknown"
    if field_obj.status == FieldStatus.DECLINED:
        return "Declined to answer"
    if field_obj.status == FieldStatus.NOT_APPLICABLE:
        return "Not applicable"
    return str(field_obj.value or default)


def _size(num_bytes: int) -> str:
    """A file size a person reads."""
    if num_bytes < 1000:
        return f"{num_bytes} bytes"
    if num_bytes < 1_000_000:
        return f"{num_bytes / 1000:.0f} KB"
    return f"{num_bytes / 1_000_000:.1f} MB"


def render_markdown(
    report: HistoryState,
    interview: Interview,
    attachments: list[dict] | None = None,
) -> str:
    """Format the structured HistoryState into a clean clinical Markdown report."""
    stamp = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")

    out: list[str] = [
        "# Clinical History Taking Report",
        "",
        f"**Prepared:** {stamp} · *{interview.patient_turns} patient turns*",
        "",
        "---",
        "",
    ]

    # 1. INFORMANT
    out += [
        "### 1. INFORMANT",
        f"- **Informant:** {_val(report.informant.informant, 'Self')}",
        f"- **Relation to Patient:** {_val(report.informant.relation_to_patient, 'Self')}",
        "",
    ]

    # 2. DEMOGRAPHIC INFORMATION
    demo = report.demographics
    out += [
        "### 2. DEMOGRAPHIC INFORMATION",
        f"- **Name:** {_val(demo.name, 'Unnamed patient')}",
        f"- **Age:** {_val(demo.age, 'Not established')}",
        f"- **Sex:** {_val(demo.sex, 'Not established')}",
        f"- **Religion:** {_val(demo.religion)}",
        f"- **Marital Status:** {_val(demo.marital_status)}",
        f"- **Address:** {_val(demo.address)}",
        f"- **Height:** {_val(demo.height, 'Not documented')}",
        f"- **Weight:** {_val(demo.weight, 'Not documented')}",
        "",
    ]

    # 3. PRESENTING COMPLAINTS
    out += [
        "### 3. PRESENTING COMPLAINTS",
    ]
    if report.presenting_complaints:
        for idx, pc in enumerate(report.presenting_complaints, 1):
            dur_str = f" ({pc.duration} {pc.duration_unit})" if pc.duration else ""
            out.append(f"{idx}. **{pc.complaint}**{dur_str}")
            if pc.original_patient_wording:
                out.append(f"   - *Patient wording:* \"{pc.original_patient_wording}\"")
    else:
        out.append("No presenting complaints recorded.")
    out.append("")

    # 4. HISTORY OF PRESENTING COMPLAINT / ILLNESS (HOPI)
    hopi = report.hopi
    out += [
        "### 4. HISTORY OF PRESENTING COMPLAINT / ILLNESS (HOPI)",
        f"- **Narrative:** {_val(hopi.narrative, 'No narrative summary available.')}",
        f"- **Onset:** {_val(hopi.onset)}",
        f"- **Site:** {_val(hopi.site)}",
        f"- **Character:** {_val(hopi.character)}",
        f"- **Severity:** {_val(hopi.severity)}",
        f"- **Frequency / Pattern:** {_val(hopi.frequency)}",
        f"- **Aggravating Factors:** {_val(hopi.aggravating_factors)}",
        f"- **Relieving Factors:** {_val(hopi.relieving_factors)}",
        f"- **Associated Symptoms:** {_val(hopi.associated_symptoms)}",
        f"- **Relevant Details:** {_val(hopi.relevant_details)}",
        "",
    ]

    # Review of Systems Findings (if discussed)
    out.append("**Relevant Review of Systems Findings:**")
    ros_findings = [f for f in report.review_of_systems.relevant_findings if f.status != FieldStatus.NOT_ASKED]
    if ros_findings:
        for f in ros_findings:
            out.append(f"- **{f.system.capitalize()} System:** {f.finding} (Reported: {f.patient_report})")
    else:
        out.append("No additional systems findings discussed.")
    out.append("")

    # 5. HISTORY OF PAST ILLNESS
    ph = report.past_history
    out += [
        "### 5. HISTORY OF PAST ILLNESS",
        f"- **Similar illness in past:** {_val(ph.similar_illness_in_past)}",
        f"- **Previous hospitalizations:** {_val(ph.previous_hospitalizations)}",
        f"- **Previous surgeries:** {_val(ph.previous_surgeries)}",
        f"- **Other relevant past illnesses:** {_val(ph.other_relevant_past_illnesses)}",
        "",
    ]

    # 6. TREATMENT HISTORY
    th = report.treatment_history
    out += [
        "### 6. TREATMENT HISTORY",
    ]
    # Highlight allergies first for safety!
    allergy_str = _val(th.drug_allergies)
    if th.drug_allergies.status in (FieldStatus.PATIENT_REPORTED, FieldStatus.CONFIRMED) and th.drug_allergies.value:
        out.append(f"- **⚠️ DRUG ALLERGIES:** **{allergy_str}**")
    else:
        out.append(f"- **Drug Allergies:** {allergy_str}")

    out.append(f"- **Other Allergies:** {_val(th.other_known_allergies)}")
    out.append(f"- **Recent Treatments:** {_val(th.recent_treatments)}")

    out.append("- **Current Medications:**")
    if th.current_medications:
        for med in th.current_medications:
            dose_freq = f" - {med.dose or 'Dose unknown'}, {med.frequency or 'Frequency unknown'}"
            reason = f" (Reason: {med.reason_if_known})" if med.reason_if_known else ""
            out.append(f"  - **{med.name}**{dose_freq}{reason}")
    else:
        out.append("  - None reported.")

    out.append("- **Previous Medications:**")
    if th.previous_medications:
        for med in th.previous_medications:
            reason = f" (Reason: {med.reason_if_known})" if med.reason_if_known else ""
            out.append(f"  - {med.name}{reason}")
    else:
        out.append("  - None reported.")
    out.append("")

    # 7. FAMILY HISTORY
    fh = report.family_history
    out += [
        "### 7. FAMILY HISTORY",
        f"- **Similar illness in family:** {_val(fh.similar_illness)}",
        f"- **Consanguinity:** {_val(fh.consanguinity)}",
        f"- **Hereditary conditions:** {_val(fh.hereditary_conditions)}",
        "- **Chronic diseases in family:**",
        f"  - *Hypertension:* {_val(fh.chronic_diseases.hypertension)}",
        f"  - *Cardiovascular disease:* {_val(fh.chronic_diseases.cardiovascular_disease)}",
        f"  - *Ischemic heart disease:* {_val(fh.chronic_diseases.ischemic_heart_disease)}",
        f"  - *Diabetes:* {_val(fh.chronic_diseases.diabetes)}",
        f"  - *Tuberculosis:* {_val(fh.chronic_diseases.tuberculosis)}",
        f"  - *Other:* {_val(fh.chronic_diseases.other)}",
    ]
    if fh.family_deaths:
        out.append("- **Family Deaths:**")
        for fd in fh.family_deaths:
            out.append(f"  - Age: {fd.age}, Cause: {fd.cause}")
    out.append("")

    # 8. OCCUPATIONAL HISTORY
    oh = report.occupational_history
    out += [
        "### 8. OCCUPATIONAL HISTORY",
        f"- **Current occupation:** {_val(oh.current_occupation)}",
        f"- **Previous occupation:** {_val(oh.previous_occupation)}",
        f"- **Workplace factors / exposures:** {_val(oh.relevant_exposures)}",
        "",
    ]

    # 9. DIETARY HISTORY
    dh = report.dietary_history
    out += [
        "### 9. DIETARY HISTORY",
        f"- **General diet:** {_val(dh.general_diet)}",
        f"- **Dietary patterns:** {_val(dh.relevant_dietary_patterns)}",
        f"- **Recent changes:** {_val(dh.recent_changes)}",
        "",
    ]

    # 10. PERSONAL HISTORY
    ph_pers = report.personal_history
    out += [
        "### 10. PERSONAL HISTORY",
        f"- **Smoking:** Status: {_val(ph_pers.smoking.status)}, Amount: {_val(ph_pers.smoking.amount)}, Duration: {_val(ph_pers.smoking.duration)}",
        f"- **Alcohol:** Status: {_val(ph_pers.alcohol.status)}, Amount: {_val(ph_pers.alcohol.amount)}, Duration: {_val(ph_pers.alcohol.duration)}",
        f"- **Bowel habits:** {_val(ph_pers.bowel_habits)}",
        f"- **Urinary habits:** {_val(ph_pers.urinary_habits)}",
        f"- **Sexual history (if relevant):** {_val(ph_pers.sexual_history)}",
        "",
    ]

    # 11. MENSTRUAL HISTORY
    mh = report.menstrual_history
    if mh.lmp.status != FieldStatus.NOT_APPLICABLE:
        out += [
            "### 11. MENSTRUAL HISTORY",
            f"- **Age at Menarche:** {_val(mh.age_at_menarche)}",
            f"- **Last Menstrual Period (LMP):** {_val(mh.lmp)}",
            f"- **Cycle Length / Pattern:** {_val(mh.menstrual_pattern.cycle_length)}",
            f"- **Duration of Flow:** {_val(mh.menstrual_pattern.duration_of_flow)}",
            f"- **Amount of Flow:** {_val(mh.menstrual_pattern.amount_of_flow)}",
            f"- **Dysmenorrhea:** {_val(mh.menstrual_pattern.dysmenorrhea)}",
            f"- **Intermenstrual Bleeding:** {_val(mh.menstrual_pattern.intermenstrual_bleeding)}",
            f"- **Age at Menopause:** {_val(mh.age_at_menopause)}",
            f"- **Menopausal Symptoms:** {_val(mh.menopausal_symptoms)}",
            f"- **Contraception Use:** {_val(mh.contraception_use)}",
            "",
        ]

    # 12. OBSTETRIC HISTORY
    ob = report.obstetric_history
    if ob.number_of_pregnancies.status != FieldStatus.NOT_APPLICABLE:
        out += [
            "### 12. OBSTETRIC HISTORY",
            f"- **Number of pregnancies:** {_val(ob.number_of_pregnancies)}",
        ]
        if ob.pregnancies:
            out.append("- **Pregnancy Outcomes:**")
            for idx, p in enumerate(ob.pregnancies, 1):
                out.append(
                    f"  {idx}. Term: {p.full_term_or_preterm}, Delivery: {p.mode_of_delivery}, "
                    f"Maternal Complications: {p.maternal_complications}, Neonatal: {p.neonatal_complications}"
                )
        out.append("")

    # 13. SOCIAL HISTORY / LIVING CIRCUMSTANCES
    sh = report.social_history
    out += [
        "### 13. SOCIAL HISTORY / LIVING CIRCUMSTANCES",
        f"- **Home environment:** {_val(sh.home_environment)}",
        f"- **Workplace environment:** {_val(sh.workplace_environment)}",
        f"- **Travel history:** {_val(sh.travel_history)}",
        f"- **Pets:** {_val(sh.pets)}",
        "",
    ]

    # 14. ATTACHMENTS / PREVIOUS REPORTS
    out += [
        "### 14. REPORTS THE PATIENT ATTACHED",
    ]
    if attachments:
        for a in attachments:
            out.append(
                f"- **{a.get('kind') or 'Test report'}** — `{a.get('filename')}` "
                f"({_size(a.get('size_bytes', 0))}, uploaded {a.get('uploaded_at')})"
            )
        out.append("")
        out.append(
            "_Files are saved in the `attachments/` folder. They are shown unread/uninterpreted._"
        )
    else:
        out.append("None attached.")
    out.append("")

    # 15. PATIENT-REPORTED INFORMATION THAT MAY NEED CLARIFICATION
    out += [
        "### 15. CLINICAL INFORMATION GAPS / DETAILS NEEDING CLARIFICATION",
    ]

    gaps = []
    # Identify fields that were ASKED but remain UNKNOWN or DECLINED, or key HOPI fields NOT_ASKED
    if hopi.severity.status == FieldStatus.NOT_ASKED:
        gaps.append("Symptom severity (0-10) was not established.")
    if th.drug_allergies.status == FieldStatus.NOT_ASKED:
        gaps.append("Drug allergy history was not verified.")
    if th.current_medications == [] and th.recent_treatments.status == FieldStatus.NOT_ASKED:
        gaps.append("Regular medication history was not discussed.")

    # Find generic UNKNOWN/DECLINED states
    for field_name, val_obj in demo.__dict__.items():
        if hasattr(val_obj, "status") and val_obj.status in (FieldStatus.UNKNOWN, FieldStatus.DECLINED):
            gaps.append(f"Demographics - {field_name.capitalize()}: {val_obj.status.name}")

    if gaps:
        for gap in gaps:
            out.append(f"- {gap}")
    else:
        out.append("No critical information gaps identified during the intake conversation.")
    out.append("")

    out += [
        "---",
        "",
        f"_{DISCLAIMER}_",
    ]

    return "\n".join(out)
