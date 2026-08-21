"""The conversation engine.

One ``Interview`` object holds the whole exchange with one patient. It streams
the assistant's text out chunk by chunk so the CLI (or any other front end) can
render it live, and it handles the two functions the interviewer can call.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone

from google.genai import types

from .config import (
    INTERVIEW_MAX_TOKENS,
    INTERVIEW_MODEL,
    INTERVIEW_THINKING,
    MAX_PATIENT_TURNS,
    PERIODIC_EXTRACTION_INTERVAL,
)
from .languages import Language
from .prompts import interviewer_system_prompt
from .history_schema import HistoryState, FieldStatus, PresentingComplaint
from .history_manager import next_question_guidance

COMPLETE_INTAKE = types.FunctionDeclaration(
    name="complete_intake",
    description=(
        "Call this once the patient has confirmed the summary you read back to them and "
        "you have said goodbye. It ends the conversation and hands the notes to the doctor. "
        "Do not call it before summarising back and getting confirmation."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "reason": types.Schema(
                type=types.Type.STRING,
                description="One short line on why the intake is complete.",
            )
        },
        required=["reason"],
    ),
)

REQUEST_TEST_UPLOAD = types.FunctionDeclaration(
    name="request_test_upload",
    description=(
        "Call this when the patient says they have had a test, scan or lab work done and "
        "may have the report with them. It opens an upload panel in front of the patient so "
        "they can attach the report for the doctor. Ask for the report in the same turn. "
        "On a front end with no upload panel this does nothing visible, so never depend on "
        "it having worked — just carry on asking what the result was."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "tests_mentioned": types.Schema(
                type=types.Type.STRING,
                description="Which tests the patient said they had, in a few words.",
            )
        },
        required=["tests_mentioned"],
    ),
)

TOOLS = [types.Tool(function_declarations=[COMPLETE_INTAKE, REQUEST_TEST_UPLOAD])]

# Finish reasons that mean the model stopped for its own reasons rather than
# because it had finished speaking.
BLOCKED_FINISHES = {
    "SAFETY",
    "PROHIBITED_CONTENT",
    "BLOCKLIST",
    "SPII",
    "RECITATION",
}


def _thinking(level: str) -> types.ThinkingConfig:
    """Thinking control for Gemini 3.x.

    On a 2.5-series model swap this for a token budget instead:
    ``types.ThinkingConfig(thinking_budget=N)`` — 0 disables, -1 is automatic.
    """
    return types.ThinkingConfig(thinking_level=level)


@dataclass
class UploadRequest:
    """The interviewer asked the patient for a test report."""

    tests_mentioned: str
    asked_at: str


@dataclass
class Interview:
    """A single patient conversation.

    Usage::

        interview = Interview(client, language, patient_name="Asha")
        for chunk in interview.open():          # the greeting
            print(chunk, end="")
        for chunk in interview.reply("my back hurts"):
            print(chunk, end="")
        if interview.finished: ...
    """

    client: object
    language: Language
    patient_name: str | None = None
    patient_sex: str | None = None
    patient_age: str | None = None
    patient_height: str | None = None
    patient_weight: str | None = None

    contents: list[types.Content] = field(default_factory=list)
    # Indices of user-role turns the app injected rather than the patient
    # typing them. Kept out of the transcript so the report never treats a
    # stage direction as something the patient said.
    _injected: set[int] = field(default_factory=set)
    upload_requests: list[UploadRequest] = field(default_factory=list)
    finished: bool = False
    finished_reason: str | None = None
    patient_turns: int = 0
    started_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )
    history_state: HistoryState = field(default_factory=HistoryState)
    question_plan: list[dict] = field(default_factory=list)
    question_plan_index: int = 0
    question_plan_attempted: bool = False
    pending_qa_pairs: list[dict[str, str]] = field(default_factory=list)
    periodic_analysis_handler: Callable[["Interview", list[dict[str, str]]], None] | None = None
    ready_for_summary: bool = False
    detected_red_flags: list[dict] = field(default_factory=list)
    soap_summary: dict | None = None
    summary_attempted: bool = False
    summary_error: str | None = None

    def __post_init__(self):
        # Default informant to patient/self
        self.history_state.informant.informant.value = "patient"
        self.history_state.informant.informant.status = FieldStatus.CONFIRMED
        self.history_state.informant.relation_to_patient.value = "self"
        self.history_state.informant.relation_to_patient.status = FieldStatus.CONFIRMED

        # Populate demographics from initial check-in details
        if self.patient_name:
            self.history_state.demographics.name.value = self.patient_name
            self.history_state.demographics.name.status = FieldStatus.PATIENT_REPORTED
        if self.patient_sex:
            self.history_state.demographics.sex.value = self.patient_sex
            self.history_state.demographics.sex.status = FieldStatus.PATIENT_REPORTED
        if self.patient_age:
            self.history_state.demographics.age.value = self.patient_age
            self.history_state.demographics.age.status = FieldStatus.PATIENT_REPORTED
        if self.patient_height:
            self.history_state.demographics.height.value = self.patient_height
            self.history_state.demographics.height.status = FieldStatus.PATIENT_REPORTED
        if self.patient_weight:
            self.history_state.demographics.weight.value = self.patient_weight
            self.history_state.demographics.weight.status = FieldStatus.PATIENT_REPORTED

    # -- request config ----------------------------------------------------
    @property
    def config(self) -> types.GenerateContentConfig:
        # The system instruction never changes during an interview, which is
        # what lets Gemini's implicit context caching hit on every turn.
        # Anything volatile must stay out of it.
        return types.GenerateContentConfig(
            system_instruction=interviewer_system_prompt(self.language, self.patient_name),
            tools=TOOLS,
            thinking_config=_thinking(INTERVIEW_THINKING),
            max_output_tokens=INTERVIEW_MAX_TOKENS,
            # We drive the function-call loop ourselves, so that a tool whose
            # only job is a side effect costs no extra request (see _run).
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )

    # -- public API --------------------------------------------------------
    def open(self) -> Iterator[str]:
        """Produce the interviewer's opening message."""
        self._append_injected("[The patient has just joined. Greet them and begin.]")
        yield from self._run()

    def reply(self, patient_text: str) -> Iterator[str]:
        """Send one patient message and stream the interviewer's answer."""
        if self.finished:
            return
        self.patient_turns += 1
        question = self._last_assistant_text() or "What has been bothering you?"
        self.contents.append(
            types.Content(role="user", parts=[types.Part(text=patient_text)])
        )
        if self.patient_turns == 1 and not self.history_state.presenting_complaints:
            self.history_state.presenting_complaints.append(PresentingComplaint(
                complaint=patient_text,
                original_patient_wording=patient_text,
                status=FieldStatus.PATIENT_REPORTED,
            ))
        self.pending_qa_pairs.append({"question": question, "answer": patient_text})
        if len(self.pending_qa_pairs) >= PERIODIC_EXTRACTION_INTERVAL:
            batch = self.pending_qa_pairs[-PERIODIC_EXTRACTION_INTERVAL:]
            self.pending_qa_pairs.clear()
            if self.periodic_analysis_handler:
                try:
                    self.periodic_analysis_handler(self, batch)
                except Exception as exc:
                    # Extraction is advisory; a failed batch must never stop chat.
                    print(f"Periodic extraction skipped: {exc}")

        # Consume the saved, one-shot guideline plan before the generic intake
        # checklist. No planner call is made from this per-message method.
        guidance = self._next_question_guidance()
        self._append_injected(guidance)

        if self.patient_turns >= MAX_PATIENT_TURNS:
            # Hard stop: wrap up cleanly instead of looping forever.
            self._append_injected(
                "[System: the interview has reached its length limit. Summarise what you "
                "have back to the patient, thank them, and call complete_intake now.]"
            )

        yield from self._run()

    def set_question_plan(self, questions: list[dict]) -> None:
        """Attach the plan persisted for this encounter; safe to call once."""
        self.question_plan = sorted(questions, key=lambda item: item["priority"])
        self.question_plan_index = 0
        self.question_plan_attempted = True

    def append_question_plan(self, questions: list[dict]) -> None:
        """Append a persisted branch without disturbing questions already consumed."""
        if questions:
            self.question_plan.extend(sorted(questions, key=lambda item: item["priority"]))

    def flush_pending_analysis(self) -> None:
        """Analyze a final two-answer remainder before summary generation."""
        if len(self.pending_qa_pairs) < 2 or not self.periodic_analysis_handler:
            return
        batch = self.pending_qa_pairs[-3:]
        self.pending_qa_pairs.clear()
        try:
            self.periodic_analysis_handler(self, batch)
        except Exception as exc:
            print(f"Final periodic extraction skipped: {exc}")

    def _last_assistant_text(self) -> str:
        for content in reversed(self.contents):
            if content.role != "model":
                continue
            text = "".join(
                part.text for part in (content.parts or [])
                if part.text and not part.thought
            ).strip()
            if text:
                return text
        return ""

    def _next_question_guidance(self) -> str:
        if self.ready_for_summary:
            return (
                "[System Guidance: The current history branch is exhausted and no additional "
                "topics are required. Read back a concise patient-facing summary, ask for any "
                "corrections, then complete the intake after confirmation.]"
            )
        if self.question_plan_index < len(self.question_plan):
            item = self.question_plan[self.question_plan_index]
            self.question_plan_index += 1
            return (
                "[System Guideline Question Plan: Ask the following saved question now, "
                "using the patient's language and plain words. Do not add a diagnosis, "
                "clinical claim, or treatment advice. "
                f"Topic: {item['topic']}. Question: {item['question']}]"
            )
        return next_question_guidance(self.history_state)

    def note_uploads(self, descriptions: list[str]) -> Iterator[str]:
        """Tell the interviewer the patient just attached reports, and stream its reply.

        The upload happens in the UI, not in the conversation, so the model would
        otherwise never know it occurred and would keep asking for the report.
        This is a stage direction, not something the patient typed, so it is
        injected and stays out of the transcript.
        """
        if self.finished or not descriptions:
            return
        attached = "; ".join(descriptions)
        self._append_injected(
            f"[The patient has just attached {len(descriptions)} test report(s) for the "
            f"doctor: {attached}. Acknowledge this briefly and warmly in one sentence, then "
            "ask what they were told the result was, and carry on. Do not claim to have read "
            "the file — you cannot see its contents.]"
        )
        yield from self._run()

    def _append_injected(self, text: str) -> None:
        self._injected.add(len(self.contents))
        self.contents.append(types.Content(role="user", parts=[types.Part(text=text)]))

    def transcript(self) -> str:
        """The conversation as plain text, for the report step and for the record."""
        lines: list[str] = []
        for index, content in enumerate(self.contents):
            if index in self._injected:
                continue
            speaker = "PATIENT" if content.role == "user" else "ASSISTANT"
            spoken = "".join(
                part.text
                for part in (content.parts or [])
                if part.text and not part.thought
            ).strip()
            if spoken:
                lines.append(f"{speaker}: {spoken}")
        return "\n\n".join(lines)

    # -- internals ---------------------------------------------------------
    def _run(self) -> Iterator[str]:
        """Call the model, streaming text, until it stops calling functions."""
        while True:
            parts: list[types.Part] = []
            finish_reason = None

            stream = self.client.models.generate_content_stream(
                model=INTERVIEW_MODEL,
                contents=self.contents,
                config=self.config,
            )
            for chunk in stream:
                for candidate in chunk.candidates or []:
                    if candidate.finish_reason:
                        finish_reason = candidate.finish_reason
                    if not candidate.content or not candidate.content.parts:
                        continue
                    for part in candidate.content.parts:
                        # Append verbatim: Gemini 3 attaches thought signatures
                        # to parts and rejects history that has lost them.
                        parts.append(part)
                        if part.text and not part.thought:
                            yield part.text

            if parts:
                self.contents.append(types.Content(role="model", parts=parts))

            name = getattr(finish_reason, "name", str(finish_reason or ""))
            if name in BLOCKED_FINISHES:
                yield (
                    "\n\n[The assistant stopped here. Please tell your doctor directly, "
                    "or call your clinic.]"
                )
                self.finished = True
                self.finished_reason = f"blocked:{name}"
                return

            calls = [p.function_call for p in parts if p.function_call]
            if not calls:
                return

            # Did the model speak to the patient in the same turn as the call?
            spoke = any(p.text and not p.thought for p in parts)

            # Every function call must get a matching response, even when one of
            # them ends the interview — otherwise the history is malformed.
            responses: list[types.Part] = []
            ending = False
            for call in calls:
                text, ends_interview = self._handle_call(call)
                ending = ending or ends_interview
                responses.append(
                    types.Part.from_function_response(
                        name=call.name, response={"result": text}
                    )
                )

            self.contents.append(types.Content(role="user", parts=responses))
            if ending:
                return

            # Our tools are side effects — opening a panel, closing the intake —
            # not information the model needs back. So if it already spoke to the
            # patient in this turn, the turn is done and we save a whole request.
            # Only when it emitted a bare call with nothing to read do we go back
            # for the words, rather than leave the patient staring at silence.
            if spoke:
                return

    def _handle_call(self, call) -> tuple[str, bool]:
        """Run one function call. Returns (result text, whether the interview ends)."""
        args = call.args or {}

        if call.name == "complete_intake":
            self.finished = True
            self.finished_reason = args.get("reason", "")
            return "Intake recorded. The conversation is now closed.", True

        if call.name == "request_test_upload":
            self.upload_requests.append(
                UploadRequest(
                    tests_mentioned=args.get("tests_mentioned", ""),
                    asked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                )
            )
            return (
                "Upload panel opened for the patient if this front end has one. Ask them for "
                "the report, and continue either way.",
                False,
            )

        return f"Unknown function {call.name!r}.", False
