"""Public clinic admission routes used by waiting-room QR codes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ...auth import resolve_clinic_qr
from ..database import get_db

router = APIRouter(prefix="/public/clinics", tags=["public-clinic"])


@router.get("/{qr_token}")
def clinic_from_qr(qr_token: str, db: Session = Depends(get_db)):
    clinic = resolve_clinic_qr(db, qr_token)
    if not clinic:
        raise HTTPException(status_code=404, detail="This clinic QR code is invalid or has been replaced.")
    return {"id": clinic.id, "name": clinic.name, "slug": clinic.slug}
