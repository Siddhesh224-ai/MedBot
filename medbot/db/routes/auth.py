"""Clinic login and QR management routes."""

from __future__ import annotations

import io
import os

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth import (
    ClinicPrincipal,
    clear_login_cookies,
    create_login_session,
    decrypt_token,
    get_current_clinic,
    require_clinic_csrf,
    set_clinic_qr,
    set_login_cookies,
    verify_password,
)
from ..database import get_db
from ..models import ClinicAccount

router = APIRouter(tags=["clinic-auth"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=500)


def _clinic_payload(principal: ClinicPrincipal) -> dict:
    return {
        "account_id": principal.account.id,
        "email": principal.account.email,
        "clinic": {
            "id": principal.clinic.id,
            "name": principal.clinic.name,
            "slug": principal.clinic.slug,
        },
    }


@router.post("/auth/login")
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)):
    account = db.scalars(
        select(ClinicAccount).where(ClinicAccount.email == body.email.strip().casefold())
    ).first()
    if not account or not account.is_active or not verify_password(account.password_hash, body.password):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    token, csrf, auth_session = create_login_session(db, account)
    db.commit()
    set_login_cookies(response, token, csrf)
    return _clinic_payload(ClinicPrincipal(account, account.clinic, auth_session))


@router.get("/auth/me")
def me(principal: ClinicPrincipal = Depends(get_current_clinic)):
    return _clinic_payload(principal)


@router.post("/auth/logout", status_code=204)
def logout(
    response: Response,
    principal: ClinicPrincipal = Depends(require_clinic_csrf),
    db: Session = Depends(get_db),
):
    principal.auth_session.revoked_at = principal.auth_session.last_seen_at
    db.commit()
    clear_login_cookies(response)


def _public_qr_url(request: Request, token: str) -> str:
    configured = os.environ.get("PUBLIC_APP_URL", "").rstrip("/")
    base = configured or str(request.base_url).rstrip("/")
    return f"{base}/#/c/{token}"


@router.get("/clinic/qr")
def clinic_qr(request: Request, principal: ClinicPrincipal = Depends(get_current_clinic)):
    token = decrypt_token(principal.clinic.qr_token_encrypted)
    return {"url": _public_qr_url(request, token), "rotated_at": principal.clinic.qr_rotated_at}


@router.get("/clinic/qr.png")
def clinic_qr_png(request: Request, principal: ClinicPrincipal = Depends(get_current_clinic)):
    token = decrypt_token(principal.clinic.qr_token_encrypted)
    image = qrcode.make(_public_qr_url(request, token))
    output = io.BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    return StreamingResponse(output, media_type="image/png")


@router.post("/clinic/qr/rotate")
def rotate_qr(
    request: Request,
    principal: ClinicPrincipal = Depends(require_clinic_csrf),
    db: Session = Depends(get_db),
):
    token = set_clinic_qr(principal.clinic)
    db.commit()
    return {"url": _public_qr_url(request, token), "rotated_at": principal.clinic.qr_rotated_at}
