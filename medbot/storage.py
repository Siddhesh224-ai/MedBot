"""Saving sessions to disk.

Everything stays on the local filesystem under ``sessions/``. Nothing is uploaded
anywhere except to the Gemini API during the conversation itself.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .config import SESSIONS_DIR
from .interview import Interview
from .schema import DoctorReport


def _slug(value: str | None) -> str:
    if not value:
        return "patient"
    cleaned = re.sub(r"[^\w\-]+", "-", value.strip().lower()).strip("-")
    return cleaned[:40] or "patient"


def _root() -> Path:
    # Read at call time, not import time, so --sessions-dir still takes effect.
    override = os.environ.get("MEDBOT_SESSIONS_DIR")
    return Path(override) if override else SESSIONS_DIR


def session_dir(patient_name: str | None) -> Path:
    """Create and return a fresh folder for one visit.

    The folder name doubles as the session id in the web front end, so two
    patients checking in during the same second must not land in the same
    folder — hence the suffix rather than ``exist_ok=True``.
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = _root() / f"{stamp}-{_slug(patient_name)}"
    path, n = base, 2
    while path.exists():
        path = base.with_name(f"{base.name}-{n}")
        n += 1
    path.mkdir(parents=True)
    return path


def save(
    directory: Path,
    interview: Interview,
    report: DoctorReport | None,
    report_markdown: str | None,
    attachments: list[dict] | None = None,
    status: str | None = None,
) -> dict[str, Path]:
    """Write the transcript, the raw record and the doctor's report."""
    written: dict[str, Path] = {}

    transcript_path = directory / "transcript.txt"
    transcript_path.write_text(interview.transcript(), encoding="utf-8")
    written["transcript"] = transcript_path

    record = {
        "id": directory.name,
        "status": status or ("complete" if interview.finished else "in-progress"),
        "saved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "started_at": interview.started_at,
        "language": interview.language.code,
        "patient_name": interview.patient_name,
        "patient_turns": interview.patient_turns,
        "finished": interview.finished,
        "finished_reason": interview.finished_reason,
        "upload_requests": [asdict(r) for r in interview.upload_requests],
        "attachments": attachments or [],
        "report": report.model_dump() if report else None,
    }
    record_path = directory / "session.json"
    record_path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    written["record"] = record_path

    if report_markdown:
        report_path = directory / "doctor-report.md"
        report_path.write_text(report_markdown, encoding="utf-8")
        written["report"] = report_path

    return written
