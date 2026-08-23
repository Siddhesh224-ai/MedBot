"""Authenticated, clinic-scoped doctor APIs."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy.orm import Session

from ...auth import ClinicPrincipal, get_current_clinic, require_clinic_csrf
from ...config import SESSIONS_DIR
from ...services.doctor_handoff import build_doctor_handoff
from ..database import get_db
from ..models import EncounterStatus, RedFlagSeverity
from ..repositories import DoctorRepository, EncounterRepository, HistoryRepository
from ..schemas import (
    AttachmentResponse,
    DoctorEncounterOverview,
    DoctorQueueItem,
    EncounterStatusUpdate,
    HistoryStateResponse,
    MessageResponse,
    PatientResponse,
    SOAPReportResponse,
)

router = APIRouter(prefix="/doctor", tags=["doctor"])


def _transcript(encounter) -> str:
    if encounter.messages:
        return "\n\n".join(
            f"{'PATIENT' if item.role.value == 'PATIENT' else 'ASSISTANT'}: {item.content}"
            for item in encounter.messages if item.role.value != "SYSTEM"
        )
    if encounter.session_id:
        root = Path(os.environ.get("MEDBOT_SESSIONS_DIR", SESSIONS_DIR)).resolve()
        path = (root / encounter.session_id / "transcript.txt").resolve()
        if root in path.parents and path.is_file():
            return path.read_text(encoding="utf-8")
    return ""


@router.get("/queue", response_model=list[DoctorQueueItem])
def get_doctor_queue(
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    encounters = DoctorRepository(db).get_queue(principal.clinic.id)
    return [DoctorQueueItem(
        encounter_id=enc.id,
        session_id=enc.session_id,
        patient_name=enc.patient.name if enc.patient else None,
        age=enc.patient.age if enc.patient else None,
        sex=enc.patient.sex if enc.patient else None,
        chief_complaint=enc.chief_complaint,
        status=enc.status,
        language=enc.language,
        started_at=enc.started_at,
        completed_at=enc.completed_at,
        has_urgent_red_flag=any(rf.severity == RedFlagSeverity.URGENT for rf in enc.red_flags),
        attachment_count=len(enc.attachments),
    ) for enc in encounters]


@router.get("/encounters/{encounter_id}", response_model=DoctorEncounterOverview)
def get_doctor_encounter(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    enc = DoctorRepository(db).get_encounter_overview(encounter_id, principal.clinic.id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    return DoctorEncounterOverview(
        encounter_id=enc.id,
        session_id=enc.session_id,
        status=enc.status,
        language=enc.language,
        started_at=enc.started_at,
        completed_at=enc.completed_at,
        patient=PatientResponse.model_validate(enc.patient) if enc.patient else None,
        chief_complaint=enc.chief_complaint,
        history_state=enc.history_snapshot,
        report_data=enc.report_data,
        report_markdown=enc.report_markdown,
        soap_report=SOAPReportResponse.model_validate(enc.soap_report) if enc.soap_report else None,
        red_flags=list(enc.red_flags),
        attachments=list(enc.attachments),
        message_count=len(enc.messages),
        transcript=_transcript(enc),
        clinical_brief=build_doctor_handoff(enc.history_snapshot, list(enc.red_flags), enc.chief_complaint),
    )


def _owned_encounter(db: Session, clinic_id: int, encounter_id: int):
    enc = EncounterRepository(db).get(encounter_id, clinic_id=clinic_id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    return enc


@router.get("/encounters/{encounter_id}/messages", response_model=list[MessageResponse])
def get_encounter_messages(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    _owned_encounter(db, principal.clinic.id, encounter_id)
    return [MessageResponse.model_validate(m) for m in EncounterRepository(db).get_messages(encounter_id)]


@router.get("/encounters/{encounter_id}/summary", response_model=SOAPReportResponse)
def get_encounter_summary(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    encounter = DoctorRepository(db).get_encounter_overview(encounter_id, principal.clinic.id)
    if not encounter:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    if not encounter.soap_report:
        raise HTTPException(status_code=404, detail="Clinical summary is pending; structured history remains available.")
    return SOAPReportResponse.model_validate(encounter.soap_report)


@router.get("/encounters/{encounter_id}/history", response_model=HistoryStateResponse | None)
def get_encounter_history(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    _owned_encounter(db, principal.clinic.id, encounter_id)
    record = HistoryRepository(db).get_latest(encounter_id)
    return HistoryStateResponse.model_validate(record) if record else None


@router.get("/encounters/{encounter_id}/attachments", response_model=list[AttachmentResponse])
def get_encounter_attachments(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    return list(_owned_encounter(db, principal.clinic.id, encounter_id).attachments)


@router.get("/encounters/{encounter_id}/attachments/{attachment_id}/file")
def get_attachment_file(
    encounter_id: int,
    attachment_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    encounter = _owned_encounter(db, principal.clinic.id, encounter_id)
    attachment = next((item for item in encounter.attachments if item.id == attachment_id), None)
    if not attachment or not attachment.storage_path:
        raise HTTPException(status_code=404, detail="Attachment not found.")
    root = Path(os.environ.get("MEDBOT_SESSIONS_DIR", SESSIONS_DIR)).resolve()
    path = Path(attachment.storage_path).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment file not found.")
    return FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.filename,
        content_disposition_type="inline",
    )



@router.get("/encounters/{encounter_id}/print", response_class=HTMLResponse)
def print_doctor_encounter(
    encounter_id: int,
    principal: ClinicPrincipal = Depends(get_current_clinic),
    db: Session = Depends(get_db),
):
    import html
    from datetime import datetime
    
    enc = DoctorRepository(db).get_encounter_overview(encounter_id, principal.clinic.id)
    if not enc:
        raise HTTPException(status_code=404, detail="Encounter not found.")
    
    brief = build_doctor_handoff(enc.history_snapshot, list(enc.red_flags), enc.chief_complaint)
    soap = enc.soap_report
    patient = enc.patient
    clinic_name = principal.clinic.name
    attachments = list(enc.attachments)
    
    # Format dates
    started_str = enc.started_at.strftime("%Y-%m-%d %H:%M") if enc.started_at else "N/A"
    completed_str = enc.completed_at.strftime("%Y-%m-%d %H:%M") if enc.completed_at else "N/A"
    print_time = datetime.now().strftime("%Y-%m-%d %H:%M")

    def esc(val):
        if val is None:
            return "—"
        return html.escape(str(val))

    # Build facts list
    facts_html = ""
    if brief.get("facts"):
        facts_html = '<div class="grid-2">'
        for fact in brief["facts"]:
            facts_html += f"""
            <div class="fact-box">
                <span class="fact-label">{esc(fact['label'])}</span>
                <span class="fact-value">{esc(fact['value'])}</span>
            </div>
            """
        facts_html += '</div>'
    else:
        facts_html = '<p class="muted">No structured intake details recorded.</p>'

    # Build attention / red flags / allergies
    attention_html = ""
    if brief.get("attention_items"):
        attention_html += '<div class="attention-section no-break">'
        attention_html += '<h3>⚠️ Clinical Attention Items</h3>'
        attention_html += '<div class="attention-grid">'
        for item in brief["attention_items"]:
            kind_class = "allergy" if item["kind"] == "allergy" else item["severity"].lower()
            kind_label = "Allergy" if item["kind"] == "allergy" else item["severity"]
            attention_html += f"""
            <div class="attention-card {kind_class}">
                <strong>{esc(kind_label)}:</strong> {esc(item['text'])}
            </div>
            """
        attention_html += '</div></div>'

    # Build SOAP report
    soap_html = ""
    if soap:
        soap_html = f"""
        <div class="soap-section no-break">
            <h3>📝 Generated SOAP Documentation</h3>
            <div class="soap-grid">
                <div class="soap-card">
                    <h4>Subjective</h4>
                    <p>{esc(soap.subjective or 'Not recorded.')}</p>
                </div>
                <div class="soap-card">
                    <h4>Objective</h4>
                    <p>{esc(soap.objective or 'No objective examination findings were provided.')}</p>
                </div>
                <div class="soap-card">
                    <h4>Assessment</h4>
                    <p>{esc(soap.assessment_notes or 'Not recorded.')}</p>
                </div>
                <div class="soap-card">
                    <h4>Plan</h4>
                    <p>{esc(soap.plan_notes or 'Not recorded.')}</p>
                </div>
            </div>
        </div>
        """
    else:
        soap_html = """
        <div class="soap-section no-break">
            <h3>📝 Generated SOAP Documentation</h3>
            <p class="muted">SOAP clinical note is still pending generation.</p>
        </div>
        """

    # Build Medications
    meds_html = ""
    if brief.get("medications"):
        meds_html = """
        <div class="meds-section no-break">
            <h3>💊 Current Medications</h3>
            <table class="clinical-table">
                <thead>
                    <tr>
                        <th>Medication Name</th>
                        <th>Dosage</th>
                        <th>Frequency</th>
                        <th>Duration</th>
                        <th>Reason</th>
                    </tr>
                </thead>
                <tbody>
        """
        for med in brief["medications"]:
            meds_html += f"""
                    <tr>
                        <td><strong>{esc(med.get('name'))}</strong></td>
                        <td>{esc(med.get('dose'))}</td>
                        <td>{esc(med.get('frequency'))}</td>
                        <td>{esc(med.get('duration'))}</td>
                        <td>{esc(med.get('reason'))}</td>
                    </tr>
            """
        meds_html += """
                </tbody>
            </table>
        </div>
        """
    else:
        meds_html = """
        <div class="meds-section no-break">
            <h3>💊 Current Medications</h3>
            <p class="muted">No current medications reported.</p>
        </div>
        """

    # Build Timeline
    timeline_html = ""
    if brief.get("timeline"):
        timeline_html = """
        <div class="timeline-section no-break">
            <h3>⏳ Timeline & Progression</h3>
            <ul class="timeline">
        """
        for evt in brief["timeline"]:
            timeline_html += f"""
                <li>
                    <span class="timeline-time">{esc(evt['when'])}</span>
                    <span class="timeline-event">{esc(evt['event'])}</span>
                </li>
            """
        timeline_html += """
            </ul>
        </div>
        """

    # Build open questions / intake gaps
    gaps_html = ""
    if brief.get("open_questions"):
        gaps_html = """
        <div class="gaps-section no-break">
            <h3>❓ Recommended Consultation Questions</h3>
            <p class="section-desc">The assistant identified the following gaps or details that should be clarified:</p>
            <ul class="bullet-list">
        """
        for q in brief["open_questions"]:
            gaps_html += f"<li>{esc(q)}</li>"
        gaps_html += "</ul></div>"

    # Build attachments list
    attachments_html = ""
    if attachments:
        attachments_html = """
        <div class="attachments-section no-break">
            <h3>📎 Patient Attachments / External Reports</h3>
            <ul class="bullet-list">
        """
        for att in attachments:
            size_str = f"{att.size_bytes // 1024} KB" if att.size_bytes else "unknown size"
            attachments_html += f"""
            <li>
                <strong>{esc(att.kind or 'Test report')}</strong>: {esc(att.filename)} ({size_str})
            </li>
            """
        attachments_html += "</ul></div>"

    # Build past & family history
    past_history = enc.history_snapshot.get("past_history") or {} if enc.history_snapshot else {}
    family_history = enc.history_snapshot.get("family_history") or {} if enc.history_snapshot else {}
    personal_history = enc.history_snapshot.get("personal_history") or {} if enc.history_snapshot else {}
    occupational_history = enc.history_snapshot.get("occupational_history") or {} if enc.history_snapshot else {}
    social_history = enc.history_snapshot.get("social_history") or {} if enc.history_snapshot else {}

    def hs_val(field):
        if not field or field.get("status") in ("NOT_ASKED", "NOT_APPLICABLE"):
            return "—"
        if field.get("status") == "UNKNOWN":
            return "Patient does not know"
        if field.get("status") == "DECLINED":
            return "Patient declined"
        return str(field.get("value") or "—")

    history_html = f"""
    <div class="history-section no-break">
        <h3>📋 Background & System History</h3>
        <table class="history-table">
            <tr>
                <td class="lbl">Similar past illness</td>
                <td>{esc(hs_val(past_history.get('similar_illness_in_past')))}</td>
                <td class="lbl">Family deaths</td>
                <td>{esc(hs_val(family_history.get('family_deaths')))}</td>
            </tr>
            <tr>
                <td class="lbl">Hospitalisations</td>
                <td>{esc(hs_val(past_history.get('previous_hospitalizations')))}</td>
                <td class="lbl">Smoking status</td>
                <td>{esc(hs_val(personal_history.get('smoking', {}).get('status')))}</td>
            </tr>
            <tr>
                <td class="lbl">Surgeries</td>
                <td>{esc(hs_val(past_history.get('previous_surgeries')))}</td>
                <td class="lbl">Alcohol status</td>
                <td>{esc(hs_val(personal_history.get('alcohol', {}).get('status')))}</td>
            </tr>
            <tr>
                <td class="lbl">Other past history</td>
                <td>{esc(hs_val(past_history.get('other_relevant_past_illnesses')))}</td>
                <td class="lbl">Occupation</td>
                <td>{esc(hs_val(occupational_history.get('current_occupation')))}</td>
            </tr>
        </table>
    </div>
    """

    # Assemble full HTML
    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Clinical Summary - {esc(patient.name if patient else 'Patient')}</title>
    <style>
        :root {{
            --ink: #0f1f2b;
            --ink-light: #40566a;
            --line: #dfe6ec;
            --navy: #0b3a5b;
            --teal: #0e7c86;
            --red: #b3261e;
            --red-wash: #fdeceb;
            --attention: #a86400;
            --attention-wash: #fdf3e2;
        }}
        
        * {{
            box-sizing: border-box;
        }}
        
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            color: var(--ink);
            background-color: #f4f7fa;
            margin: 0;
            padding: 40px 20px;
            line-height: 1.5;
            -webkit-print-color-adjust: exact;
            print-color-adjust: exact;
        }}
        
        .no-print-bar {{
            background: #fff;
            border-bottom: 1px solid var(--line);
            padding: 12px 24px;
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            display: flex;
            justify-content: space-between;
            align-items: center;
            box-shadow: 0 2px 8px rgba(0,0,0,0.05);
            z-index: 1000;
        }}
        
        .btn {{
            background: var(--teal);
            color: white;
            border: none;
            padding: 8px 16px;
            font-size: 14px;
            font-weight: 600;
            border-radius: 6px;
            cursor: pointer;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            text-decoration: none;
            transition: background 0.2s;
        }}
        .btn:hover {{
            background: var(--navy);
        }}
        
        .page {{
            max-width: 900px;
            margin: 40px auto 0;
            background: white;
            padding: 40px;
            border-radius: 12px;
            box-shadow: 0 4px 20px rgba(15,31,43,0.06);
            border: 1px solid var(--line);
        }}
        
        .header {{
            border-bottom: 2px solid var(--ink);
            padding-bottom: 16px;
            margin-bottom: 24px;
            display: flex;
            justify-content: space-between;
            align-items: flex-end;
        }}
        
        .header-title h1 {{
            margin: 0;
            font-size: 26px;
            color: var(--navy);
            font-weight: 800;
            letter-spacing: -0.02em;
        }}
        
        .header-title p {{
            margin: 4px 0 0 0;
            color: var(--ink-light);
            font-size: 14px;
            text-transform: uppercase;
            font-weight: 600;
            letter-spacing: 0.05em;
        }}
        
        .header-meta {{
            text-align: right;
            font-size: 13px;
            color: var(--ink-light);
        }}
        
        /* Patient metrics grid */
        .patient-grid {{
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 16px;
            margin-bottom: 24px;
        }}
        
        .metric-box {{
            border: 1px solid var(--line);
            border-radius: 8px;
            padding: 12px 16px;
            background-color: #fafbfc;
        }}
        
        .metric-box label {{
            display: block;
            font-size: 11px;
            text-transform: uppercase;
            color: var(--ink-light);
            font-weight: 700;
            margin-bottom: 4px;
            letter-spacing: 0.03em;
        }}
        
        .metric-box span {{
            font-size: 16px;
            font-weight: 700;
            color: var(--ink);
        }}
        
        /* Sections */
        h3 {{
            border-bottom: 1px solid var(--ink);
            padding-bottom: 6px;
            margin-top: 28px;
            margin-bottom: 14px;
            font-size: 17px;
            color: var(--ink);
            text-transform: uppercase;
            letter-spacing: 0.02em;
        }}
        
        h4 {{
            margin: 0 0 8px 0;
            font-size: 14px;
            color: var(--navy);
            text-transform: uppercase;
            letter-spacing: 0.01em;
        }}
        
        .grid-2 {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 16px;
        }}
        
        .fact-box {{
            border-bottom: 1px solid var(--line);
            padding: 8px 0;
            display: flex;
            justify-content: space-between;
            align-items: baseline;
        }}
        
        .fact-label {{
            font-size: 13px;
            color: var(--ink-light);
            font-weight: 500;
        }}
        
        .fact-value {{
            font-size: 14px;
            font-weight: 700;
            text-align: right;
        }}
        
        /* Attention Items */
        .attention-grid {{
            display: flex;
            flex-direction: column;
            gap: 8px;
        }}
        
        .attention-card {{
            padding: 10px 16px;
            border-radius: 8px;
            font-size: 13.5px;
            border-left: 4px solid var(--ink-light);
        }}
        
        .attention-card.allergy {{
            background: var(--red-wash);
            border-left: 4px solid var(--red);
            color: #721c24;
        }}
        
        .attention-card.urgent {{
            background: var(--red-wash);
            border-left: 4px solid var(--red);
            color: #721c24;
        }}
        
        .attention-card.moderate {{
            background: var(--attention-wash);
            border-left: 4px solid var(--attention);
            color: #856404;
        }}
        
        .attention-card.info {{
            background: #eef2f6;
            border-left: 4px solid var(--teal);
            color: #1e3a47;
        }}
        
        /* SOAP Grid */
        .soap-grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
        }}
        
        .soap-card {{
            border: 1px solid var(--line);
            border-radius: 8px;
            padding: 16px;
            background: #fafbfc;
        }}
        
        .soap-card p {{
            margin: 0;
            font-size: 13px;
            white-space: pre-wrap;
            color: #243542;
        }}
        
        /* Table styles */
        .clinical-table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 8px;
        }}
        
        .clinical-table th, .clinical-table td {{
            padding: 8px 12px;
            text-align: left;
            font-size: 13px;
            border-bottom: 1px solid var(--line);
        }}
        
        .clinical-table th {{
            background-color: #f0f4f7;
            font-weight: 700;
            color: var(--navy);
        }}
        
        .history-table {{
            width: 100%;
            border-collapse: collapse;
        }}
        
        .history-table td {{
            padding: 6px 10px;
            font-size: 13px;
            border-bottom: 1px solid var(--line);
        }}
        
        .history-table td.lbl {{
            font-weight: 600;
            color: var(--ink-light);
            width: 25%;
            background-color: #fafbfc;
        }}
        
        /* Timeline */
        .timeline {{
            list-style: none;
            padding: 0;
            margin: 0;
            position: relative;
            padding-left: 20px;
            border-left: 2px solid var(--line);
        }}
        
        .timeline li {{
            margin-bottom: 12px;
            position: relative;
        }}
        
        .timeline li::before {{
            content: "";
            position: absolute;
            left: -26px;
            top: 4px;
            width: 10px;
            height: 10px;
            border-radius: 50%;
            background: var(--teal);
            border: 2px solid white;
        }}
        
        .timeline-time {{
            font-weight: 700;
            font-size: 12px;
            color: var(--ink-light);
            display: block;
            margin-bottom: 2px;
        }}
        
        .timeline-event {{
            font-size: 13.5px;
        }}
        
        .bullet-list {{
            margin: 0;
            padding-left: 20px;
        }}
        
        .bullet-list li {{
            font-size: 13.5px;
            margin-bottom: 6px;
        }}
        
        .section-desc {{
            font-size: 13px;
            color: var(--ink-light);
            margin: 0 0 10px 0;
        }}
        
        .muted {{
            color: var(--ink-light);
            font-style: italic;
            font-size: 13px;
        }}
        
        .disclaimer {{
            border-top: 1px solid var(--line);
            padding-top: 12px;
            margin-top: 36px;
            font-size: 11px;
            color: var(--ink-light);
            text-align: center;
        }}
        
        @media print {{
            body {{
                background: white;
                padding: 0;
                margin: 0;
            }}
            .no-print-bar {{
                display: none !important;
            }}
            .page {{
                border: none;
                box-shadow: none;
                margin: 0;
                padding: 0;
                max-width: 100%;
            }}
            .no-break {{
                page-break-inside: avoid;
            }}
            h3 {{
                margin-top: 20px;
            }}
        }}
    </style>
</head>
<body>

    <div class="no-print-bar">
        <span>Clinical Intake Report for <strong>{esc(patient.name if patient else 'Patient')}</strong></span>
        <div>
            <button class="btn" onclick="window.print()">🖨️ Send to Printer / Save as PDF</button>
            <button class="btn" style="background:#6f8496" onclick="window.close()">Close Tab</button>
        </div>
    </div>

    <div class="page">
        <div class="header">
            <div class="header-title">
                <h1>{esc(clinic_name)}</h1>
                <p>Clinical Intake summary &amp; history</p>
            </div>
            <div class="header-meta">
                <div>Encounter ID: #{esc(enc.id)}</div>
                <div>Intake: {esc(started_str)} to {esc(completed_str)}</div>
                <div>Report Printed: {esc(print_time)}</div>
            </div>
        </div>

        <div class="patient-grid">
            <div class="metric-box">
                <label>Patient Name</label>
                <span>{esc(patient.name if patient else 'Unnamed Patient')}</span>
            </div>
            <div class="metric-box">
                <label>Age / Sex</label>
                <span>{" / ".join([x for x in [esc(patient.age), esc(patient.sex)] if x != "—"]) if patient else "—"}</span>
            </div>
            <div class="metric-box">
                <label>Height / Weight</label>
                <span>{" / ".join([x for x in [esc(patient.height), esc(patient.weight)] if x != "—"]) if patient else "—"}</span>
            </div>
        </div>

        <div style="margin-bottom: 12px;">
            <strong>Chief Complaint:</strong> {esc(enc.chief_complaint or 'Chief complaint not recorded')}
        </div>

        {attention_html}

        {soap_html}

        <div class="no-break">
            <h3>🔍 30-Second Clinical Brief</h3>
            {facts_html}
        </div>

        {meds_html}

        {timeline_html}

        {history_html}

        {gaps_html}

        {attachments_html}

        <div class="disclaimer">
            Collected from the patient’s own account by an automated intake assistant. Not verified, not a diagnosis, and not treatment advice.
        </div>
    </div>

    <script>
        // Auto trigger browser print window
        window.onload = function() {{
            setTimeout(function() {{
                window.print();
            }}, 500);
        }};
    </script>
</body>
</html>
"""
    return HTMLResponse(content=html_content)


@router.patch("/encounters/{encounter_id}/status", response_model=dict)

def update_encounter_status(
    encounter_id: int,
    body: EncounterStatusUpdate,
    principal: ClinicPrincipal = Depends(require_clinic_csrf),
    db: Session = Depends(get_db),
):
    encounter = _owned_encounter(db, principal.clinic.id, encounter_id)
    EncounterRepository(db).update_status(encounter, body.status)
    db.commit()
    return {"encounter_id": encounter_id, "status": body.status}
