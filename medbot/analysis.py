"""Reading the uploaded test reports — the seam, not the feature.

**Status: future scope. Nothing here reads a report yet.**

The wiring exists so that adding this later is a change in one file rather than
a change across the stack: the API already asks for an analysis for every
attachment, the doctor's view already has a place to put one, and both already
handle the "not available" answer. Filling in ``analyse`` is the whole job.

What it would take
------------------
Gemini accepts PDFs and images directly, so the shape is roughly::

    uploaded = client.files.upload(file=path)
    response = client.models.generate_content(
        model=ANALYSIS_MODEL,
        contents=[uploaded, "Extract every measurement..."],
        config=types.GenerateContentConfig(
            system_instruction=ANALYSIS_SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=ReportAnalysis,
            thinking_config=types.ThinkingConfig(thinking_level="HIGH"),
        ),
    )

Before that ships, three things have to be true, and none of them are code:

1. **It must not diagnose.** The rest of this project is careful never to
   interpret — it records what the patient said. An analysis that says "likely
   anaemia" breaks that promise and changes what the software is. The useful,
   honest version extracts values, marks which sit outside the lab's own
   reference range, and stops there.
2. **Out-of-range is the lab's judgement, not ours.** Reference ranges are
   printed on the report and vary by lab, method, age and sex. Read them off
   the page; never apply a built-in table.
3. **A wrong number is worse than no number.** OCR of a photographed lab sheet
   misreads decimal points. Every extracted value needs the page and line it
   came from, shown next to it, so the doctor can check it in one glance — and
   anything the model is unsure of should be dropped rather than guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Flip to True in the commit that implements analyse(). The API reports this to
# the frontend, which decides between the real panel and the placeholder.
AVAILABLE = False

UNAVAILABLE_MESSAGE = (
    "Automated reading of uploaded reports is planned but not implemented. "
    "The file is stored and shown to the doctor exactly as the patient sent it."
)


@dataclass
class Measurement:
    """One line off a lab report."""

    name: str = ""
    value: str = ""
    unit: str = ""
    reference_range: str = ""      # as printed on the report, never assumed
    outside_range: bool = False    # per the report's own range
    found_on: str = ""             # page / section, so the doctor can verify


@dataclass
class ReportAnalysis:
    """What a finished analysis would hand the doctor. Deliberately not a verdict."""

    document_type: str = ""        # "Complete blood count", "Chest X-ray report"
    report_date: str = ""
    performed_by: str = ""         # lab or imaging centre named on the report
    measurements: list[Measurement] = field(default_factory=list)
    stated_conclusion: str = ""    # the reporting clinician's own words, quoted
    unreadable_parts: str = ""     # what the model could not make out


def analyse(client, path, content_type: str) -> ReportAnalysis | None:
    """Read one uploaded report. Returns ``None`` while this is unimplemented.

    Callers must handle ``None`` — that is the contract, and it is what keeps
    this stub from being a landmine.
    """
    return None
