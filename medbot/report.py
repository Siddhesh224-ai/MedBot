"""Turn a finished interview into the doctor's report."""

from __future__ import annotations

from datetime import datetime, timezone

from google.genai import types

from .config import REPORT_MAX_TOKENS, REPORT_MODEL, REPORT_THINKING
from .interview import Interview, _thinking
from .languages import Language
from .prompts import report_system_prompt
from .schema import NOT_DISCUSSED, DoctorReport

DISCLAIMER = (
    "Collected by an automated intake assistant from the patient's own account. "
    "Not a clinical assessment, not verified, and contains no diagnosis."
)


def generate(
    client,
    interview: Interview,
    report_language: Language,
    patient_name: str | None = None,
) -> DoctorReport:
    """Extract the structured report from the transcript.

    Thinks hard: this is written once, read by a clinician, and needs to be
    faithful to what was actually said.
    """
    name_note = f"\nThe patient's name is {patient_name}." if patient_name else ""

    response = client.models.generate_content(
        model=REPORT_MODEL,
        contents=(
            "Here is the full intake conversation. Produce the report."
            f"{name_note}\n\n"
            "--- TRANSCRIPT ---\n"
            f"{interview.transcript()}"
        ),
        config=types.GenerateContentConfig(
            system_instruction=report_system_prompt(report_language, interview.language),
            response_mime_type="application/json",
            response_schema=DoctorReport,
            thinking_config=_thinking(REPORT_THINKING),
            max_output_tokens=REPORT_MAX_TOKENS,
        ),
    )

    report = response.parsed
    if not isinstance(report, DoctorReport):
        finish = ""
        if response.candidates and response.candidates[0].finish_reason:
            finish = f" (finish_reason={response.candidates[0].finish_reason})"
        raise RuntimeError(
            f"The model did not return a usable report{finish}. "
            "The transcript is still saved."
        )
    return report


def _size(num_bytes: int) -> str:
    """A file size a person reads, never the "0 KB" that a small file rounds to."""
    if num_bytes < 1000:
        return f"{num_bytes} bytes"
    if num_bytes < 1_000_000:
        return f"{num_bytes / 1000:.0f} KB"
    return f"{num_bytes / 1_000_000:.1f} MB"


def render_markdown(
    report: DoctorReport,
    interview: Interview,
    attachments: list[dict] | None = None,
) -> str:
    """Format the report so a doctor can scan it in under a minute."""
    stamp = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")

    out: list[str] = [
        "# Pre-appointment summary",
        "",
        f"**{report.one_line_summary}**",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Patient | {report.patient_name} |",
        f"| Age / sex | {report.age_and_sex} |",
        f"| Interview language | {report.interview_language} |",
        f"| Prepared | {stamp} |",
        "",
    ]

    out += [
        "## In the patient's words",
        "",
        f"> {report.main_concern_in_patients_words}",
        "",
        "## Symptoms",
        "",
    ]

    if report.symptoms:
        for i, s in enumerate(report.symptoms, 1):
            out += [
                f"### {i}. {s.problem}",
                "",
                f"- **Where:** {s.where_in_the_body}",
                f"- **Started:** {s.when_it_started}",
                f"- **Since then:** {s.how_it_has_changed}",
                f"- **Pattern:** {s.pattern}",
                f"- **Severity:** {s.severity_out_of_10}",
                f"- **Worse with:** {s.makes_it_worse}",
                f"- **Better with:** {s.makes_it_better}",
                f"- **Alongside it:** {s.other_symptoms_with_it}",
                "",
            ]
    else:
        out += [NOT_DISCUSSED, ""]

    out += [
        "## Tests already done",
        "",
    ]

    if report.tests_already_done:
        for t in report.tests_already_done:
            out += [
                f"- **{t.test}** ({t.when}, {t.where})",
                f"  - Patient was told: {t.result_in_patients_words}",
                f"  - Report: {t.report_available}",
            ]
    else:
        out.append(NOT_DISCUSSED)

    out += ["", "## Reports the patient attached", ""]
    if attachments:
        out += [
            f"- **{a.get('kind') or 'Test report'}** — `{a.get('filename')}` "
            f"({_size(a.get('size_bytes', 0))}, uploaded {a.get('uploaded_at')})"
            for a in attachments
        ]
        out += [
            "",
            f"_{len(attachments)} file(s) saved in the `attachments/` folder of this session. "
            "They are the patient's own documents, shown to you unread and uninterpreted — "
            "automated reading of them is not implemented._",
        ]
    else:
        out.append("None attached.")

    out += [
        "",
        "## Timeline",
        "",
        report.timeline,
        "",
        "## Already tried",
        "",
        report.already_tried,
        "",
        "## Current medications",
        "",
    ]

    if report.current_medications:
        out += [
            f"- **{m.name}** — {m.dose_and_frequency} (for {m.reason})"
            for m in report.current_medications
        ]
    else:
        out.append(NOT_DISCUSSED)

    out += [
        "",
        "## Background",
        "",
        f"- **Medical history:** {report.relevant_medical_history}",
        f"- **Allergies:** {report.allergies}",
        f"- **Family history:** {report.family_history}",
        f"- **Lifestyle / social:** {report.lifestyle_and_social}",
        "",
        "## What the patient wants to ask",
        "",
        report.patient_questions_for_doctor,
        "",
        "## Not established in the interview",
        "",
        report.information_gaps,
        "",
        "---",
        "",
        f"_{DISCLAIMER}_",
        "",
        f"_Interview started {interview.started_at} · "
        f"{interview.patient_turns} patient messages._",
    ]

    return "\n".join(out)
