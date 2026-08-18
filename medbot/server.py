"""HTTP front door for the intake assistant.

``Interview`` is UI-agnostic on purpose; this module is the thinnest layer that
turns it into something a browser can talk to. It adds three things the CLI
never needed:

* **Streaming over SSE** — the assistant's text arrives word by word, and the
  same stream carries the out-of-band events (the
  upload panel should open) that the CLI printed as banners.
* **File uploads** — test reports the patient already has, stored next to the
  transcript.
* **A doctor's view** — read straight off disk, so a finished visit survives a
  restart of this process.

Run it with::

    uvicorn medbot.server:app --reload --port 8000

State: live interviews are held in memory, keyed by the session folder name.
Every completed visit is on disk, so a restart loses only conversations that
are mid-flight. That is the right trade for a clinic-floor demo; a real
deployment would put the live ones in Redis and everything else behind auth.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import analysis, attachments as attachments_mod, report as report_mod, storage
from .config import DEFAULT_REPORT_LANGUAGE, SESSIONS_DIR
from .interview import Interview
from .languages import DEFAULT_LANGUAGE, LANGUAGES, Language, detect, resolve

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
def create_session(body: NewSession) -> dict:
    client()  # fail here, at check-in, rather than mid-conversation
    try:
        language = resolve(body.language) or DEFAULT_LANGUAGE
        report_language = resolve(body.report_language) or LANGUAGES[DEFAULT_REPORT_LANGUAGE]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    name = (body.patient_name or "").strip() or None
    directory = storage.session_dir(name)
    interview = Interview(client=client(), language=language, patient_name=name)
    session = LiveSession(
        id=directory.name,
        directory=directory,
        interview=interview,
        report_language=report_language,
    )
    SESSIONS[session.id] = session
    _checkpoint(session)

    return {
        "id": session.id,
        "patient_name": name,
        "language": language.code,
        "language_name": language.native_name,
        "report_language": report_language.code,
        "started_at": interview.started_at,
    }


@api.post("/sessions/{session_id}/open")
def open_session(session_id: str) -> StreamingResponse:
    """The interviewer's greeting."""
    session = live(session_id)
    if session.interview.contents:
        raise HTTPException(status_code=409, detail="This check-in has already started.")
    return _sse_response(stream(session, session.interview.open()))


@api.post("/sessions/{session_id}/messages")
def send_message(session_id: str, body: Message) -> StreamingResponse:
    session = live(session_id)
    if session.interview.finished:
        raise HTTPException(status_code=409, detail="This check-in is already finished.")

    return _sse_response(stream(session, session.interview.reply(body.text.strip())))


@api.post("/sessions/{session_id}/detect-language")
def detect_language(session_id: str, body: Message) -> dict:
    """Work out the patient's language from a sample before the interview opens."""
    session = live(session_id)
    if session.interview.contents:
        raise HTTPException(status_code=409, detail="Too late — the interview has started.")
    language = detect(client(), body.text)
    session.interview.language = language
    return {"code": language.code, "native_name": language.native_name,
            "english_name": language.english_name}


# --- attachments -------------------------------------------------------------
@api.post("/sessions/{session_id}/attachments")
async def upload(
    session_id: str,
    file: UploadFile = File(...),
    kind: str = Form(""),
) -> dict:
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
    return record


@api.post("/sessions/{session_id}/attachments/acknowledge")
def acknowledge(session_id: str) -> StreamingResponse:
    """Let the interviewer respond to files that were just attached."""
    session = live(session_id)
    pending = [a for a in session.attachments if not a.get("acknowledged")]
    for item in pending:
        item["acknowledged"] = True
    descriptions = [f"{a.get('kind') or 'test report'} ({a['filename']})" for a in pending]
    return _sse_response(stream(session, session.interview.note_uploads(descriptions)))


@api.delete("/sessions/{session_id}/attachments/{attachment_id}")
def remove_attachment(session_id: str, attachment_id: str) -> dict:
    session = live(session_id)
    for index, item in enumerate(session.attachments):
        if item["id"] == attachment_id:
            attachments_mod.remove(session.directory, item)
            session.attachments.pop(index)
            _checkpoint(session)
            return {"removed": attachment_id}
    raise HTTPException(status_code=404, detail="No such attachment.")


@api.get("/sessions/{session_id}/attachments/{attachment_id}/file")
def attachment_file(session_id: str, attachment_id: str) -> FileResponse:
    """Serve the patient's own document to the doctor's view, read from disk."""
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
def attachment_analysis(session_id: str, attachment_id: str) -> dict:
    """Future scope. Answers honestly rather than 404-ing, so the UI can say why."""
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
def finish(session_id: str) -> dict:
    """Write the doctor's report. Safe to call on an interview cut short."""
    session = live(session_id)
    interview = session.interview

    if interview.patient_turns == 0:
        raise HTTPException(status_code=400, detail="Nothing was said, so there is nothing to report.")

    with session.lock:
        report = markdown = None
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

        storage.save(
            session.directory,
            interview,
            report,
            markdown,
            session.attachments,
            status="complete",
        )

    return {
        "id": session.id,
        "report": report.model_dump() if report else None,
        "markdown": markdown,
        "error": error,
        "attachments": session.attachments,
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
def queue() -> list[dict]:
    """The waiting list, newest first."""
    root = sessions_root()
    if not root.exists():
        return []

    rows = []
    for directory in sorted(root.iterdir(), reverse=True):
        record_path = directory / "session.json"
        if not directory.is_dir() or not record_path.exists():
            continue
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        report = record.get("report") or {}
        rows.append(
            {
                "id": directory.name,
                "patient_name": record.get("patient_name") or "Unnamed patient",
                "status": record.get("status")
                or ("complete" if report else "in-progress"),
                "started_at": record.get("started_at"),
                "saved_at": record.get("saved_at"),
                "language": record.get("language"),
                "summary": report.get("one_line_summary"),
                "attachment_count": len(record.get("attachments") or []),
            }
        )
    return rows


@api.get("/doctor/sessions/{session_id}")
def doctor_session(session_id: str) -> dict:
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
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api)


@app.get("/")
def root() -> dict:
    return {
        "service": "medbot",
        "docs": "/docs",
        "frontend": "run `npm run dev` in web/ and open http://localhost:5173",
    }
