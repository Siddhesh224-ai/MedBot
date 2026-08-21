"""Clinic authentication, QR admission, and patient visit-token helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from .db.database import get_db
from .db.models import Clinic, ClinicAccount, ClinicAuthSession, Encounter

AUTH_COOKIE = "medbot_clinic_session"
CSRF_COOKIE = "medbot_csrf"
VISIT_COOKIE = "medbot_patient_visit"
SESSION_HOURS = 12
VISIT_HOURS = 12

_passwords = PasswordHasher()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _secret() -> bytes:
    value = os.environ.get("AUTH_SECRET_KEY", "").strip()
    if len(value) < 32:
        raise RuntimeError("AUTH_SECRET_KEY must be set to at least 32 characters")
    return value.encode("utf-8")


def _digest(value: str) -> str:
    return hmac.new(_secret(), value.encode("utf-8"), hashlib.sha256).hexdigest()


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(_secret()).digest()))


def encrypt_token(token: str) -> str:
    return _fernet().encrypt(token.encode("utf-8")).decode("ascii")


def decrypt_token(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Stored QR token cannot be decrypted with AUTH_SECRET_KEY") from exc


def new_qr_token() -> str:
    return secrets.token_urlsafe(32)


def set_clinic_qr(clinic: Clinic, token: str | None = None) -> str:
    raw = token or new_qr_token()
    clinic.qr_token_hash = _digest(raw)
    clinic.qr_token_encrypted = encrypt_token(raw)
    clinic.qr_rotated_at = _now()
    return raw


def resolve_clinic_qr(db: Session, token: str) -> Clinic | None:
    if not token or len(token) > 200:
        return None
    return db.scalars(select(Clinic).where(Clinic.qr_token_hash == _digest(token))).first()


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters")
    return _passwords.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _passwords.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def cookie_secure() -> bool:
    return os.environ.get("COOKIE_SECURE", "").lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class ClinicPrincipal:
    account: ClinicAccount
    clinic: Clinic
    auth_session: ClinicAuthSession


def create_login_session(db: Session, account: ClinicAccount) -> tuple[str, str, ClinicAuthSession]:
    token = secrets.token_urlsafe(48)
    csrf = secrets.token_urlsafe(32)
    session = ClinicAuthSession(
        account_id=account.id,
        token_hash=_digest(token),
        csrf_token_hash=_digest(csrf),
        expires_at=_now() + timedelta(hours=SESSION_HOURS),
    )
    account.last_login_at = _now()
    db.add(session)
    db.flush()
    return token, csrf, session


def set_login_cookies(response: Response, token: str, csrf: str) -> None:
    common = dict(max_age=SESSION_HOURS * 3600, secure=cookie_secure(), samesite="lax", path="/")
    response.set_cookie(AUTH_COOKIE, token, httponly=True, **common)
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, **common)


def clear_login_cookies(response: Response) -> None:
    response.delete_cookie(AUTH_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def get_current_clinic(request: Request, db: Session = Depends(get_db)) -> ClinicPrincipal:
    raw = request.cookies.get(AUTH_COOKIE)
    if not raw:
        raise HTTPException(status_code=401, detail="Clinic login required.")
    stmt = (
        select(ClinicAuthSession)
        .options(joinedload(ClinicAuthSession.account).joinedload(ClinicAccount.clinic))
        .where(ClinicAuthSession.token_hash == _digest(raw))
    )
    auth_session = db.scalars(stmt).first()
    if (
        not auth_session
        or auth_session.revoked_at is not None
        or auth_session.expires_at <= _now()
        or not auth_session.account.is_active
    ):
        raise HTTPException(status_code=401, detail="Clinic session is invalid or expired.")
    auth_session.last_seen_at = _now()
    return ClinicPrincipal(auth_session.account, auth_session.account.clinic, auth_session)


def require_clinic_csrf(
    request: Request,
    principal: ClinicPrincipal = Depends(get_current_clinic),
) -> ClinicPrincipal:
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get("X-CSRF-Token", "")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")
    if not secrets.compare_digest(_digest(header), principal.auth_session.csrf_token_hash):
        raise HTTPException(status_code=403, detail="CSRF validation failed.")
    return principal


def issue_visit_token(encounter: Encounter, response: Response) -> str:
    token = secrets.token_urlsafe(48)
    encounter.patient_access_token_hash = _digest(token)
    encounter.patient_access_expires_at = _now() + timedelta(hours=VISIT_HOURS)
    response.set_cookie(
        VISIT_COOKIE,
        token,
        max_age=VISIT_HOURS * 3600,
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
        path="/api",
    )
    return token


def verify_visit(request: Request, encounter: Encounter | None) -> None:
    raw = request.cookies.get(VISIT_COOKIE)
    if (
        not encounter
        or not raw
        or not encounter.patient_access_token_hash
        or not encounter.patient_access_expires_at
        or encounter.patient_access_expires_at <= _now()
        or not secrets.compare_digest(_digest(raw), encounter.patient_access_token_hash)
    ):
        raise HTTPException(status_code=404, detail="Patient session not found.")
