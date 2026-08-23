"""HTTP front door for the intake assistant.

``Interview`` is UI-agnostic on purpose; this module is the thinnest layer that
turns it into something a browser can talk to. It adds three things the CLI
never needed:

* **Streaming over SSE** — the assistant's text arrives word by word, and the
  same stream carries the out-of-band events (the
  upload panel should open) that the CLI printed as banners.
* **File uploads** — test reports the patient already has, stored next to the
  transcript.
* **A doctor's view** — clinic-scoped PostgreSQL records with disk-backed raw
  transcripts and attachment bytes.

Run it with::

    uvicorn medbot.server:app --reload --port 8000

State: live interviews are held in memory, keyed by the session folder name.
Completed structured visits are in PostgreSQL and transcripts are checkpointed
to disk. Clinic accounts and patient visit cookies protect their respective
routes. A multi-process deployment still needs shared live-session state.
"""

from __future__ import annotations

import io
import json
import os
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import analysis, attachments as attachments_mod, report as report_mod, storage
from .config import DEFAULT_REPORT_LANGUAGE, SESSIONS_DIR, VOICE_ENABLED
from .interview import Interview
from .languages import DEFAULT_LANGUAGE, LANGUAGES, Language, detect, resolve
from .db.routes.patient import router as patient_router
from .db.routes.doctor import router as doctor_db_router
from .db.routes.auth import router as auth_router
from .db.routes.public import router as public_router
from .db.database import get_db
from .auth import get_current_clinic, issue_visit_token, resolve_clinic_qr, verify_visit

# DB integration — gracefully disabled if DATABASE_URL is not configured
def _try_db_write(fn, *args, **kwargs):
    """Best-effort DB write: logs errors but never breaks the main request."""
    try:
        fn(*args, **kwargs)
    except Exception as exc:
        import traceback
        print(f"[DB write skipped] {exc}")
        traceback.print_exc()

# --- client -----------------------------------------------------------------
try:  # load .env at import so /health can answer honestly before the first turn
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

_client = None
_client_lock = threading.Lock()


def client():
    """One shared genai client, created on first use so import never fails."""
    global _client
    with _client_lock:
        if _client is None:
            if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
                raise HTTPException(
                    status_code=503,
                    detail="No GEMINI_API_KEY on the server. Put one in .env and restart.",
                )
            from google import genai

            _client = genai.Client()
        return _client


# --- in-memory live sessions -------------------------------------------------
@dataclass
class LiveSession:
    id: str
    directory: Path
    interview: Interview
    report_language: Language
    attachments: list[dict] = field(default_factory=list)
    # One turn at a time per session: two overlapping streams would interleave
    # writes into the same `contents` list and corrupt the history.
    lock: threading.Lock = field(default_factory=threading.Lock)
    # How much of the interview state the client has already been told about,
    # so each stream only emits what is new.
    seen_uploads: int = 0


SESSIONS: dict[str, LiveSession] = {}


def live(session_id: str) -> LiveSession:
    session = SESSIONS.get(session_id)
    if session is None:
        raise HTTPException(
            status_code=404,
            detail="That check-in is no longer active. Please start again.",
        )
    return session


def sessions_root() -> Path:
    return Path(os.environ.get("MEDBOT_SESSIONS_DIR") or SESSIONS_DIR)


# --- request bodies ----------------------------------------------------------
class NewSession(BaseModel):
    patient_name: str | None = None
    # A language code, or "auto" to work it out from the first message.
    language: str = "en"
    report_language: str = DEFAULT_REPORT_LANGUAGE
    sex: str | None = None
    age: str | None = None
    height: str | None = None
    weight: str | None = None
    clinic_token: str = Field(min_length=20, max_length=200)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


# --- SSE ---------------------------------------------------------------------
def sse(event: str, data: dict | None = None) -> str:
    return f"event: {event}\ndata: {json.dumps(data or {}, ensure_ascii=False)}\n\n"


def stream(session: LiveSession, chunks: Iterator[str]) -> Iterator[str]:
    """Wrap a run of the interview as server-sent events.

    Text is forwarded as it arrives. Between chunks we check whether the model
    called one of its tools, because that is how the patient finds out they
    should seek help now, or that the upload panel has opened — neither shows up
    in the text stream itself.
    """
    if not session.lock.acquire(blocking=False):
        yield sse("error", {"message": "Still answering the previous message."})
        return
    try:
        for chunk in chunks:
            if chunk:
                yield sse("chunk", {"text": chunk})
            yield from _tool_events(session)
        yield from _tool_events(session)

        interview = session.interview
        yield sse(
            "done",
            {
                "finished": interview.finished,
                "reason": interview.finished_reason,
                "patient_turns": interview.patient_turns,
            },
        )
    except Exception as exc:  # a broken turn must not kill the whole check-in
        yield sse("error", {"message": _friendly(exc)})
    finally:
        session.lock.release()
        _checkpoint(session)


def _tool_events(session: LiveSession) -> Iterator[str]:
    interview = session.interview
    while session.seen_uploads < len(interview.upload_requests):
        request = interview.upload_requests[session.seen_uploads]
        session.seen_uploads += 1
        yield sse("upload_request", {"tests": request.tests_mentioned})


def _friendly(exc: Exception) -> str:
    text = str(exc)
    if "404" in text and "model" in text.lower():
        return ("The configured Gemini model is not available to this API key. "
                "Run `python -m medbot --list-models` and update medbot/config.py.")
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "The Gemini API is rate-limiting this key. Wait a moment and try again."
    if "401" in text or "403" in text or "API key" in text:
        return "The Gemini API rejected the key. Check GEMINI_API_KEY in .env."
    return f"Something went wrong talking to the model: {text}"


def _checkpoint(session: LiveSession) -> None:
    """Write the visit to disk as it stands, so nothing is lost on a crash."""
    try:
        storage.save(session.directory, session.interview, None, None, session.attachments)
    except Exception:
        pass


# --- API ---------------------------------------------------------------------
api = APIRouter(prefix="/api")


@api.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "key_configured": bool(
            os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        ),
        "analysis_available": analysis.AVAILABLE,
        "clinic_auth_configured": len(os.environ.get("AUTH_SECRET_KEY", "")) >= 32,
        "voice_enabled": VOICE_ENABLED and bool(os.environ.get("ELEVENLABS_API_KEY")) and bool(os.environ.get("DEEPGRAM_API_KEY")),
    }


@api.get("/languages")
def languages() -> list[dict]:
    return [
        {
            "code": lang.code,
            "english_name": lang.english_name,
            "native_name": lang.native_name,
            "greeting": lang.greeting,
        }
        for lang in LANGUAGES.values()
    ]


@api.post("/sessions")
def create_session(body: NewSession, response: Response) -> dict:
    client()  # fail here, at check-in, rather than mid-conversation
    try:
        language = resolve(body.language) or DEFAULT_LANGUAGE
        report_language = resolve(body.report_language) or LANGUAGES[DEFAULT_REPORT_LANGUAGE]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    from .db.database import get_session
    from .db.models import EncounterStatus
    from .db.repositories import EncounterRepository, PatientRepository

    db = get_session()
    clinic = resolve_clinic_qr(db, body.clinic_token)
    if not clinic:
        db.close()
        raise HTTPException(status_code=404, detail="This clinic QR code is invalid or has been replaced.")
    clinic_data = {"id": clinic.id, "name": clinic.name, "slug": clinic.slug}

    name = (body.patient_name or "").strip() or None
    directory = storage.session_dir(name)
    interview = Interview(
        client=client(),
        language=language,
        patient_name=name,
        patient_sex=body.sex,
        patient_age=body.age,
        patient_height=body.height,
        patient_weight=body.weight,
    )
    session = LiveSession(
        id=directory.name,
        directory=directory,
        interview=interview,
        report_language=report_language,
    )
    interview.periodic_analysis_handler = _run_periodic_analysis
    SESSIONS[session.id] = session
    _checkpoint(session)

    try:
        p_repo = PatientRepository(db)
        e_repo = EncounterRepository(db)
        patient = p_repo.create(
            name=name,
            age=body.age,
            sex=body.sex,
            height=body.height,
            weight=body.weight,
            clinic_id=clinic.id,
        )
        encounter = e_repo.create(
            patient_id=patient.id,
            session_id=directory.name,
            language=language.code,
            report_language=report_language.code,
            clinic_id=clinic.id,
        )
        e_repo.update_status(encounter, EncounterStatus.INTAKE_IN_PROGRESS)
        issue_visit_token(encounter, response)
        db.commit()
        encounter_id = encounter.id
    except Exception:
        db.rollback()
        SESSIONS.pop(session.id, None)
        raise
    finally:
        db.close()

    return {
        "id": session.id,
        "patient_name": name,
        "language": language.code,
        "language_name": language.native_name,
        "report_language": report_language.code,
        "started_at": interview.started_at,
        "encounter_id": encounter_id,
        "clinic": clinic_data,
    }


def _authorize_patient(request: Request, session_id: str) -> None:
    from .db.database import get_session
    from .db.repositories import EncounterRepository

    db = get_session()
    try:
        verify_visit(request, EncounterRepository(db).get_by_session_id(session_id))
    finally:
        db.close()


@api.post("/sessions/{session_id}/open")
def open_session(session_id: str, request: Request) -> StreamingResponse:
    """The interviewer's greeting."""
    _authorize_patient(request, session_id)
    session = live(session_id)
    if session.interview.contents:
        raise HTTPException(status_code=409, detail="This check-in has already started.")
    return _sse_response(stream(session, session.interview.open()))


@api.post("/sessions/{session_id}/messages")
def send_message(session_id: str, body: Message, request: Request) -> StreamingResponse:
    _authorize_patient(request, session_id)
    session = live(session_id)
    if session.interview.finished:
        raise HTTPException(status_code=409, detail="This check-in is already finished.")

    patient_text = body.text.strip()
    _prepare_initial_question_plan(session, patient_text)
    return _sse_response(stream(session, session.interview.reply(patient_text)))


def _prepare_initial_question_plan(session: LiveSession, complaint: str) -> None:
    """Plan once after the first complaint; failures preserve the legacy flow."""
    interview = session.interview
    if interview.question_plan_attempted:
        return
    interview.question_plan_attempted = True

    def _db_plan():
        from .db.database import get_session
        from .db.repositories import EncounterRepository
        from .services.question_planner import create_question_plan_for_encounter

        db = get_session()
        try:
            repo = EncounterRepository(db)
            encounter = repo.get_by_session_id(session.id)
            if not encounter:
                return
            repo.set_chief_complaint(encounter, complaint)
            plan = create_question_plan_for_encounter(
                db, encounter, client=client()
            )
            db.commit()
            interview.set_question_plan(plan.questions)
        finally:
            db.close()

    _try_db_write(_db_plan)


def _run_periodic_analysis(interview: Interview, qa_pairs: list[dict[str, str]]) -> None:
    """Persist one three-answer batch; errors are contained by Interview.reply."""
    from .db.database import get_session
    from .db.repositories import EncounterRepository
    from .services.periodic_extraction import analyze_answer_batch

    session = next((item for item in SESSIONS.values() if item.interview is interview), None)
    if not session:
        return
    db = get_session()
    try:
        encounter = EncounterRepository(db).get_by_session_id(session.id)
        if not encounter:
            return
        outcome = analyze_answer_batch(
            db,
            encounter,
            qa_pairs,
            interview.history_state,
            {
                "patient_turns": interview.patient_turns,
                "question_plan_index": interview.question_plan_index,
                "remaining_plan_topics": [
                    item["topic"] for item in interview.question_plan[interview.question_plan_index:]
                ],
                "ready_for_summary": interview.ready_for_summary,
            },
            client=client(),
        )
        db.commit()
        interview.history_state = outcome.history
        interview.append_question_plan(outcome.appended_questions)
        interview.ready_for_summary = outcome.ready_for_summary
        known = {
            (item["description"].casefold(), item["severity"])
            for item in interview.detected_red_flags
        }
        interview.detected_red_flags.extend(
            item for item in outcome.red_flags
            if (item["description"].casefold(), item["severity"]) not in known
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@api.post("/sessions/{session_id}/detect-language")
def detect_language(session_id: str, body: Message, request: Request) -> dict:
    """Work out the patient's language from a sample before the interview opens."""
    _authorize_patient(request, session_id)
    session = live(session_id)
    if session.interview.contents:
        raise HTTPException(status_code=409, detail="Too late — the interview has started.")
    language = detect(client(), body.text)
    session.interview.language = language
    return {"code": language.code, "native_name": language.native_name,
            "english_name": language.english_name}


# --- voice (TTS + STT) -------------------------------------------------------

class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: str = "en"


@api.post("/sessions/{session_id}/synthesize")
async def synthesize(session_id: str, body: SynthesizeRequest, request: Request) -> StreamingResponse:
    """Convert the bot's text reply to MP3 audio using ElevenLabs TTS.

    The frontend calls this after the SSE stream closes, passing the fully
    assembled bot reply. Returns a streaming audio/mpeg response so the
    browser can begin playing before the entire file is ready.
    """
    _authorize_patient(request, session_id)
    # Confirm the session exists (raises 404 otherwise)
    live(session_id)

    from .services import voice

    try:
        audio_stream = voice.synthesize_stream(body.text, body.language)
        return StreamingResponse(audio_stream, media_type="audio/mpeg")
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"TTS failed: {exc}") from exc


@api.post("/sessions/{session_id}/transcribe")
async def transcribe(
    session_id: str,
    request: Request,
    audio: UploadFile = File(...),
) -> dict:
    """Transcribe a patient's audio recording to text using Deepgram STT.

    Accepts any audio format the browser's MediaRecorder produces (WebM/Opus
    is the default on Chrome/Firefox). Returns ``{"text": "..."}`` which the
    frontend then forwards to the normal /messages endpoint unchanged.
    """
    _authorize_patient(request, session_id)
    session = live(session_id)
    language_code = session.interview.language.code

    from .services import voice

    data = await audio.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty audio file.")
    try:
        text = voice.transcribe_audio(data, language_code)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"STT failed: {exc}") from exc

    return {"text": text}


# --- attachments -------------------------------------------------------------
@api.post("/sessions/{session_id}/attachments")
async def upload(
    session_id: str,
    request: Request,
    file: UploadFile = File(...),
    kind: str = Form(""),
) -> dict:
    _authorize_patient(request, session_id)
    session = live(session_id)
    data = await file.read()
    try:
        saved = attachments_mod.save(
            session.directory, file.filename or "report", data, kind
        )
    except attachments_mod.RejectedUpload as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record = saved.to_dict()
    record["analysis"] = None
    record["analysis_status"] = "available" if analysis.AVAILABLE else "not_implemented"
    session.attachments.append(record)
    _checkpoint(session)
    def _db_attachment():
        from .db.database import get_session
        from .db.repositories import EncounterRepository
        db = get_session()
        try:
            repo = EncounterRepository(db)
            encounter = repo.get_by_session_id(session_id)
            if encounter:
                repo.save_attachment_record(
                    encounter,
                    filename=saved.filename,
                    content_type=saved.content_type,
                    storage_path=str(attachments_mod.path_of(session.directory, saved)),
                    size_bytes=saved.size_bytes,
                    kind=saved.kind,
                    attachment_key=saved.id,
                )
                db.commit()
        finally:
            db.close()
    _try_db_write(_db_attachment)
    return record


@api.post("/sessions/{session_id}/attachments/acknowledge")
def acknowledge(session_id: str, request: Request) -> StreamingResponse:
    """Let the interviewer respond to files that were just attached."""
    _authorize_patient(request, session_id)
    session = live(session_id)
    pending = [a for a in session.attachments if not a.get("acknowledged")]
    for item in pending:
        item["acknowledged"] = True
    descriptions = [f"{a.get('kind') or 'test report'} ({a['filename']})" for a in pending]
    return _sse_response(stream(session, session.interview.note_uploads(descriptions)))


@api.delete("/sessions/{session_id}/attachments/{attachment_id}")
def remove_attachment(session_id: str, attachment_id: str, request: Request) -> dict:
    _authorize_patient(request, session_id)
    session = live(session_id)
    for index, item in enumerate(session.attachments):
        if item["id"] == attachment_id:
            attachments_mod.remove(session.directory, item)
            session.attachments.pop(index)
            _checkpoint(session)
            def _db_remove_attachment():
                from .db.database import get_session
                from .db.repositories import EncounterRepository
                db = get_session()
                try:
                    encounter = EncounterRepository(db).get_by_session_id(session_id)
                    attachment = next(
                        (entry for entry in (encounter.attachments if encounter else []) if entry.attachment_key == attachment_id),
                        None,
                    )
                    if attachment:
                        db.delete(attachment)
                        db.commit()
                finally:
                    db.close()
            _try_db_write(_db_remove_attachment)
            return {"removed": attachment_id}
    raise HTTPException(status_code=404, detail="No such attachment.")


@api.get("/sessions/{session_id}/attachments/{attachment_id}/file")
def attachment_file(session_id: str, attachment_id: str, request: Request) -> FileResponse:
    """Serve the patient's own document to the doctor's view, read from disk."""
    _authorize_patient(request, session_id)
    directory, record = _on_disk(session_id)
    for item in record.get("attachments", []):
        if item["id"] == attachment_id:
            path = attachments_mod.path_of(directory, item)
            if not path.exists():
                raise HTTPException(status_code=404, detail="File missing from disk.")
            return FileResponse(
                path,
                media_type=item["content_type"],
                # inline: the doctor should see it in the page, not download it
                headers={"Content-Disposition": f'inline; filename="{item["filename"]}"'},
            )
    raise HTTPException(status_code=404, detail="No such attachment.")


@api.get("/sessions/{session_id}/attachments/{attachment_id}/analysis")
def attachment_analysis(session_id: str, attachment_id: str, request: Request) -> dict:
    """Future scope. Answers honestly rather than 404-ing, so the UI can say why."""
    _authorize_patient(request, session_id)
    _on_disk(session_id)
    if not analysis.AVAILABLE:
        return {
            "attachment_id": attachment_id,
            "status": "not_implemented",
            "message": analysis.UNAVAILABLE_MESSAGE,
        }
    raise HTTPException(status_code=501, detail="analyse() is not wired up yet.")


# --- finishing and the doctor's view ----------------------------------------
@api.post("/sessions/{session_id}/finish")
def finish(session_id: str, request: Request) -> dict:
    """Write the doctor's report. Safe to call on an interview cut short."""
    _authorize_patient(request, session_id)
    session = live(session_id)
    interview = session.interview

    if interview.patient_turns == 0:
        raise HTTPException(status_code=400, detail="Nothing was said, so there is nothing to report.")

    with session.lock:
        interview.flush_pending_analysis()
        report = markdown = None
        soap_payload = interview.soap_summary
        error = None
        try:
            report = report_mod.generate(
                client(), interview, session.report_language, interview.patient_name
            )
            markdown = report_mod.render_markdown(report, interview, session.attachments)
        except Exception as exc:
            # The transcript is still worth keeping, and the doctor still needs
            # to know this patient checked in.
            error = _friendly(exc)

        if not interview.summary_attempted:
            interview.summary_attempted = True
            try:
                from .services.soap_generator import SOAPGenerationService, history_has_patient_data
                include_transcript = bool(interview.pending_qa_pairs) or not history_has_patient_data(
                    interview.history_state
                )
                soap_payload = SOAPGenerationService(client()).generate(
                    interview.history_state,
                    interview.detected_red_flags,
                    interview.transcript() if include_transcript else "",
                ).model_dump()
                interview.soap_summary = soap_payload
                interview.summary_error = None
            except Exception as exc:
                interview.summary_error = _friendly(exc)
                error = error or interview.summary_error
        elif interview.summary_error:
            error = error or interview.summary_error

        storage.save(
            session.directory,
            interview,
            report,
            markdown,
            session.attachments,
            status="complete" if soap_payload else "summary-pending",
            soap_report=soap_payload,
        )

    # --- persist final state to PostgreSQL (best-effort) ---
    def _db_finish():
        from .db.database import get_session
        from .db.repositories import EncounterRepository, HistoryRepository, SOAPReportRepository
        from .db.models import EncounterStatus
        db = get_session()
        try:
            e_repo = EncounterRepository(db)
            enc = e_repo.get_by_session_id(session.id)
            if enc:
                e_repo.update_report(
                    enc,
                    report.model_dump() if report else None,
                    markdown,
                )
                if hasattr(interview, "history_state"):
                    e_repo.update_history(enc, interview.history_state.model_dump())
                    h_repo = HistoryRepository(db)
                    h_repo.save(enc, interview.history_state.model_dump())
                if soap_payload:
                    SOAPReportRepository(db).save(enc, soap_payload)
                    e_repo.update_status(enc, EncounterStatus.READY_FOR_DOCTOR)
                else:
                    e_repo.update_status(enc, EncounterStatus.SUMMARY_PENDING)
                db.commit()
        finally:
            db.close()
    _try_db_write(_db_finish)
    # --- end DB ---

    return {
        "id": session.id,
        "report": report.model_dump() if report else None,
        "markdown": markdown,
        "error": error,
        "attachments": session.attachments,
        "soap_report": soap_payload,
        "summary_pending": soap_payload is None,
    }


def _on_disk(session_id: str) -> tuple[Path, dict]:
    """Load one saved visit. The doctor's view never touches live memory."""
    if "/" in session_id or ".." in session_id:
        raise HTTPException(status_code=400, detail="Bad session id.")
    directory = sessions_root() / session_id
    record_path = directory / "session.json"
    if not record_path.exists():
        raise HTTPException(status_code=404, detail="No such session.")
    return directory, json.loads(record_path.read_text(encoding="utf-8"))


@api.get("/doctor/sessions")
def queue(
    principal=Depends(get_current_clinic),
    db=Depends(get_db),
) -> list[dict]:
    """The waiting list, newest first."""
    root = sessions_root()
    if not root.exists():
        return []

    from .db.repositories import DoctorRepository
    allowed = {
        encounter.session_id
        for encounter in DoctorRepository(db).get_queue(principal.clinic.id)
        if encounter.session_id
    }
    rows = []
    for directory in sorted(root.iterdir(), reverse=True):
        record_path = directory / "session.json"
        if not directory.is_dir() or not record_path.exists():
            continue
        if directory.name not in allowed:
            continue
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        report = record.get("report") or {}
        soap = record.get("soap_report") or {}
        red_flags = record.get("red_flags") or []
        rows.append(
            {
                "id": directory.name,
                "patient_name": record.get("patient_name") or "Unnamed patient",
                "status": record.get("status")
                or ("complete" if report else "in-progress"),
                "started_at": record.get("started_at"),
                "saved_at": record.get("saved_at"),
                "language": record.get("language"),
                "summary": soap.get("subjective") or report.get("one_line_summary"),
                "attachment_count": len(record.get("attachments") or []),
                "has_urgent_red_flag": any(
                    item.get("severity") == "URGENT" for item in red_flags
                ),
            }
        )
    return rows


@api.get("/doctor/sessions/{session_id}")
def doctor_session(
    session_id: str,
    principal=Depends(get_current_clinic),
    db=Depends(get_db),
) -> dict:
    from .db.repositories import EncounterRepository
    if not EncounterRepository(db).get_by_session_id(session_id, principal.clinic.id):
        raise HTTPException(status_code=404, detail="No such session.")
    directory, record = _on_disk(session_id)
    markdown_path = directory / "doctor-report.md"
    transcript_path = directory / "transcript.txt"
    return {
        **record,
        "markdown": markdown_path.read_text(encoding="utf-8") if markdown_path.exists() else None,
        "transcript": transcript_path.read_text(encoding="utf-8") if transcript_path.exists() else "",
        "analysis_available": analysis.AVAILABLE,
        "analysis_message": analysis.UNAVAILABLE_MESSAGE,
    }


def _sse_response(generator: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            # nginx and friends buffer SSE into uselessness without this.
            "X-Accel-Buffering": "no",
        },
    )


# --- app ---------------------------------------------------------------------
app = FastAPI(
    title="Intake assistant",
    description="Pre-appointment patient intake, and the doctor's view of it.",
    version="1.0",
)

# The Vite dev server runs on another port. In production the built frontend is
# served from this same origin and none of this applies.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://book-limelight-scooter.ngrok-free.dev",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)
app.include_router(api)
# Register new DB-backed routes
app.include_router(patient_router, prefix="/api")
app.include_router(doctor_db_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(public_router, prefix="/api")


@app.get("/")
def root() -> dict:
    return {
        "service": "medbot",
        "docs": "/docs",
        "frontend": "run `npm run dev` in web/ and open http://localhost:5173",
    }
