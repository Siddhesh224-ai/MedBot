"""Test reports the patient uploads during the interview.

A patient who has already had blood work or a scan is carrying the single most
useful thing the doctor could have before the appointment. This module is the
storage side of that: validate what arrives, write it next to the transcript,
and hand back a record the doctor's view can list.

Files live inside the session folder (``sessions/<id>/attachments/``) alongside
the transcript, so one folder is still the whole visit and deleting it deletes
everything. Nothing is sent anywhere.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

# What a patient plausibly has on their phone: a lab PDF, or a photo of one.
ALLOWED_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".txt": "text/plain",
}

MAX_BYTES = 20 * 1024 * 1024

ATTACHMENTS_DIRNAME = "attachments"


class RejectedUpload(Exception):
    """The file cannot be accepted. The message is shown to the patient."""


@dataclass
class Attachment:
    """One uploaded test report."""

    id: str
    filename: str          # what the patient's device called it
    stored_name: str       # what it is called on disk
    content_type: str
    size_bytes: int
    kind: str              # what the patient says it is: "blood test", "MRI"
    uploaded_at: str

    def to_dict(self) -> dict:
        return asdict(self)

    def describe(self) -> str:
        """One line for the interviewer and for the doctor's report."""
        return f"{self.kind or 'Test report'} — {self.filename}"


def _safe_stem(name: str) -> str:
    stem = Path(name).stem
    cleaned = re.sub(r"[^\w\-]+", "-", stem).strip("-")
    return cleaned[:60] or "report"


def _extension(name: str) -> str:
    return Path(name).suffix.lower()


def directory_for(session_dir: Path) -> Path:
    return session_dir / ATTACHMENTS_DIRNAME


def save(session_dir: Path, filename: str, data: bytes, kind: str = "") -> Attachment:
    """Validate and write one uploaded report. Raises ``RejectedUpload``."""
    extension = _extension(filename)
    if extension not in ALLOWED_TYPES:
        allowed = ", ".join(sorted(ALLOWED_TYPES))
        raise RejectedUpload(
            f"That file type is not accepted. Please upload one of: {allowed}."
        )
    if not data:
        raise RejectedUpload("That file was empty.")
    if len(data) > MAX_BYTES:
        raise RejectedUpload(
            f"That file is {len(data) / 1_000_000:.1f} MB. The limit is "
            f"{MAX_BYTES // 1_000_000} MB — try photographing one page at a time."
        )

    identifier = secrets.token_hex(6)
    stored_name = f"{identifier}-{_safe_stem(filename)}{extension}"

    folder = directory_for(session_dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / stored_name).write_bytes(data)

    return Attachment(
        id=identifier,
        filename=Path(filename).name,
        stored_name=stored_name,
        content_type=ALLOWED_TYPES[extension],
        size_bytes=len(data),
        kind=kind.strip(),
        uploaded_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def path_of(session_dir: Path, attachment: Attachment | dict) -> Path:
    stored = attachment["stored_name"] if isinstance(attachment, dict) else attachment.stored_name
    # Defend the path even though stored_name is generated, not user-supplied:
    # this function is what a URL parameter ultimately reaches.
    resolved = (directory_for(session_dir) / Path(stored).name).resolve()
    root = directory_for(session_dir).resolve()
    if root not in resolved.parents:
        raise RejectedUpload("Bad attachment path.")
    return resolved


def remove(session_dir: Path, attachment: Attachment | dict) -> None:
    try:
        path_of(session_dir, attachment).unlink(missing_ok=True)
    except RejectedUpload:
        pass
