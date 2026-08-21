"""Administrative commands for clinic provisioning and credential resets."""

from __future__ import annotations

import argparse
import getpass
import os
import re
from datetime import datetime, timezone

from dotenv import load_dotenv
from sqlalchemy import select, update

load_dotenv()

from .auth import decrypt_token, hash_password, set_clinic_qr
from .db.database import get_session
from .db.models import Clinic, ClinicAccount, ClinicAuthSession, Encounter, Patient


def _slug(value: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", value.strip().casefold()).strip("-")
    if not clean:
        raise ValueError("Clinic name must contain letters or numbers")
    return clean[:100]


def _password(confirm: bool = True) -> str:
    first = getpass.getpass("Password (minimum 12 characters): ")
    if confirm and first != getpass.getpass("Confirm password: "):
        raise ValueError("Passwords do not match")
    return first


def create_clinic(args: argparse.Namespace) -> None:
    db = get_session()
    try:
        slug = args.slug or _slug(args.name)
        email = args.email.strip().casefold()
        if db.scalar(select(Clinic.id).where(Clinic.slug == slug)):
            raise ValueError(f"Clinic slug already exists: {slug}")
        if db.scalar(select(ClinicAccount.id).where(ClinicAccount.email == email)):
            raise ValueError(f"Account email already exists: {email}")
        clinic = Clinic(name=args.name.strip(), slug=slug)
        token = set_clinic_qr(clinic)
        db.add(clinic)
        db.flush()
        db.add(ClinicAccount(clinic_id=clinic.id, email=email, password_hash=hash_password(_password())))
        if args.adopt_unassigned:
            db.execute(update(Patient).where(Patient.clinic_id.is_(None)).values(clinic_id=clinic.id))
            db.execute(update(Encounter).where(Encounter.clinic_id.is_(None)).values(clinic_id=clinic.id))
        db.commit()
        base = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173").rstrip("/")
        print(f"Clinic created: {clinic.name} (id={clinic.id})")
        print(f"Login email: {email}")
        print(f"Waiting-room QR URL: {base}/#/c/{token}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def reset_password(args: argparse.Namespace) -> None:
    db = get_session()
    try:
        account = db.scalars(
            select(ClinicAccount).where(ClinicAccount.email == args.email.strip().casefold())
        ).first()
        if not account:
            raise ValueError("Clinic account not found")
        account.password_hash = hash_password(_password())
        db.execute(
            update(ClinicAuthSession)
            .where(ClinicAuthSession.account_id == account.id, ClinicAuthSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )
        db.commit()
        print("Password updated. Existing login sessions were revoked.")
    finally:
        db.close()


def show_qr(args: argparse.Namespace) -> None:
    db = get_session()
    try:
        clinic = db.scalars(select(Clinic).where(Clinic.slug == args.slug)).first()
        if not clinic:
            raise ValueError("Clinic not found")
        token = decrypt_token(clinic.qr_token_encrypted)
        base = os.environ.get("PUBLIC_APP_URL", "http://localhost:5173").rstrip("/")
        print(f"{base}/#/c/{token}")
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="MedicalChatBOT clinic administration")
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create-clinic")
    create.add_argument("--name", required=True)
    create.add_argument("--email", required=True)
    create.add_argument("--slug")
    create.add_argument("--adopt-unassigned", action="store_true")
    create.set_defaults(func=create_clinic)

    reset = commands.add_parser("reset-password")
    reset.add_argument("--email", required=True)
    reset.set_defaults(func=reset_password)

    qr = commands.add_parser("show-qr")
    qr.add_argument("--slug", required=True)
    qr.set_defaults(func=show_qr)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
