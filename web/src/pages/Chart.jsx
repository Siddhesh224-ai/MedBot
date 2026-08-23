import { useState } from 'react'
import AttachmentViewer from '../components/AttachmentViewer.jsx'
import { fileUrl } from '../api.js'

function value(field) {
  if (!field || ['NOT_ASKED', 'NOT_APPLICABLE'].includes(field.status)) return null
  if (field.status === 'UNKNOWN') return 'Patient does not know'
  if (field.status === 'DECLINED') return 'Patient declined'
  return field.value || null
}

function CompactList({ items, empty = 'Nothing relevant was reported.' }) {
  const visible = items.filter((item) => item?.value)
  if (!visible.length) return <p className="muted">{empty}</p>
  return <dl className="compact-list">{visible.map((item) => <div key={item.label}><dt>{item.label}</dt><dd>{item.value}</dd></div>)}</dl>
}

function Detail({ title, children, open = false }) {
  return <details className="card detail" open={open}><summary>{title}</summary><div className="detail-body">{children}</div></details>
}

export default function Chart({ id, data }) {
  const [openAttachment, setOpenAttachment] = useState(null)
  const hs = data.history_state || {}
  const brief = data.clinical_brief || { facts: [], attention_items: [], timeline: [], open_questions: [], medications: [], allergies: {} }
  const patient = data.patient || {}
  const attachments = data.attachments || []
  const soap = data.soap_report

  const past = hs.past_history || {}
  const family = hs.family_history || {}
  const personal = hs.personal_history || {}
  const occupation = hs.occupational_history || {}
  const social = hs.social_history || {}

  return (
    <div className="handoff">
      <header className="handoff-head">
        <div className="handoff-kicker">
          <div>
            <span className="chip done">Patient handoff</span>
            <span style={{ marginLeft: '8px' }}>{data.status.replaceAll('_', ' ').toLowerCase()}</span>
          </div>
          <button 
            type="button" 
            className="btn ghost small print-btn"
            onClick={() => window.open(`/api/doctor/encounters/${id}/print`, '_blank')}
            style={{ 
              display: 'flex', 
              alignItems: 'center', 
              gap: '6px',
              textTransform: 'none',
              fontSize: '12px',
              padding: '4px 8px',
              marginTop: '-4px'
            }}
          >
            🖨️ Print Report
          </button>
        </div>
        <h1>{brief.chief_complaint || data.chief_complaint || 'Chief complaint not recorded'}</h1>
        <div className="patient-line"><strong>{patient.name || 'Unnamed patient'}</strong><span>{[patient.age, patient.sex].filter(Boolean).join(' · ') || 'Age/sex not recorded'}</span><span>{data.language?.toUpperCase()}</span><span>{attachments.length} attachment{attachments.length === 1 ? '' : 's'}</span></div>
      </header>

      {brief.attention_items.length > 0 && <section className="attention-strip">
        <h2>Needs attention</h2>
        <div>{brief.attention_items.map((item, index) => <article key={`${item.kind}-${index}`} className={item.kind === 'allergy' ? 'allergy-item' : 'flag-item'}><strong>{item.kind === 'allergy' ? 'Allergy' : item.severity}</strong><span>{item.text}</span></article>)}</div>
        <small>Patient-reported observations for clinician review; not diagnoses or automated triage.</small>
      </section>}

      <section className="card brief-card">
        <div className="section-title"><div><span>30-second brief</span><h2>What matters for this visit</h2></div><span className="source-note">Patient-reported unless stated otherwise</span></div>
        {brief.facts.length ? <div className="brief-grid">{brief.facts.map((fact) => <div className="brief-fact" key={fact.label}><span>{fact.label}</span><strong>{fact.value}</strong></div>)}</div> : <p className="muted">Structured details are still being collected. The transcript remains available below.</p>}
      </section>

      <div className="handoff-two">
        <section className="card timeline-card">
          <div className="section-title"><h2>Timeline</h2></div>
          {brief.timeline.length ? <ol className="timeline">{brief.timeline.map((event, index) => <li key={index}><span>{event.when}</span><p>{event.event}</p></li>)}</ol> : <p className="muted">No reliable chronology was established.</p>}
        </section>
        <section className={`card gaps-card ${brief.open_questions.length ? 'has-gaps' : ''}`}>
          <div className="section-title"><h2>Clarify in consultation</h2></div>
          {brief.open_questions.length ? <ul>{brief.open_questions.map((question) => <li key={question}>{question}</li>)}</ul> : <p className="muted">No high-value intake gaps identified.</p>}
        </section>
      </div>

      <section className="card meds-card">
        <div><h2>Medications</h2>{brief.medications.length ? <ul className="med-list">{brief.medications.map((med, index) => <li key={`${med.name}-${index}`}><strong>{med.name}</strong><span>{[med.dose, med.frequency, med.duration, med.reason && `for ${med.reason}`].filter(Boolean).join(' · ') || 'Details not reported'}</span></li>)}</ul> : <p className="muted">No current medications recorded.</p>}</div>
        <div><h2>Allergies</h2><CompactList items={[{ label: 'Drug', value: brief.allergies.drug }, { label: 'Other', value: brief.allergies.other }]} empty="Allergy status was not established." /></div>
      </section>

      <Detail title="Past medical and surgical history">
        <CompactList items={[
          { label: 'Similar illness', value: value(past.similar_illness_in_past) },
          { label: 'Hospitalisations', value: value(past.previous_hospitalizations) },
          { label: 'Surgeries', value: value(past.previous_surgeries) },
          { label: 'Other relevant history', value: value(past.other_relevant_past_illnesses) },
        ]} />
      </Detail>

      <Detail title="Family, social and lifestyle history">
        <CompactList items={[
          { label: 'Family history', value: value(family.other_relevant_history) || value(family.similar_illness) },
          { label: 'Smoking', value: value(personal.smoking?.status) },
          { label: 'Alcohol', value: value(personal.alcohol?.status) },
          { label: 'Occupation', value: value(occupation.current_occupation) },
          { label: 'Relevant exposures', value: value(occupation.relevant_exposures) || value(social.relevant_environmental_exposures) },
          { label: 'Travel', value: value(social.travel_history) },
        ]} />
      </Detail>

      <Detail title={`Attachments (${attachments.length})`} open={attachments.length > 0}>
        {attachments.length ? <div className="attach-grid">{attachments.map((file) => <button className="attach" key={file.id} onClick={() => setOpenAttachment(file)}><span className="preview">{file.content_type?.startsWith('image/') ? <img src={fileUrl(id, file.id)} alt="" /> : <span className="glyph">{file.content_type?.includes('pdf') ? 'PDF' : 'FILE'}</span>}</span><span className="body"><span className="k">{file.kind || 'Report'}</span><span className="f">{file.filename}</span></span></button>)}</div> : <p className="muted">No files attached.</p>}
      </Detail>

      <Detail title="Generated SOAP documentation">
        {soap ? <div className="soap-grid"><div><h3>Subjective</h3><p>{soap.subjective || 'Not recorded.'}</p></div><div><h3>Objective</h3><p>{soap.objective || 'No objective examination findings were provided.'}</p></div><div><h3>Assessment notes</h3><p>{soap.assessment_notes || 'Not recorded.'}</p></div><div><h3>Plan notes</h3><p>{soap.plan_notes || 'Not recorded.'}</p></div></div> : <p className="muted">SOAP generation is pending. The structured handoff above remains available.</p>}
      </Detail>

      <Detail title={`Raw transcript (${data.message_count || 0} saved messages)`}>
        <pre className="transcript">{data.transcript || 'No transcript is available.'}</pre>
      </Detail>

      <p className="handoff-disclaimer">Collected from the patient’s own account by an automated intake assistant. Not verified, not a diagnosis, and not treatment advice.</p>
      {openAttachment && <AttachmentViewer sessionId={id} attachment={openAttachment} onClose={() => setOpenAttachment(null)} />}
    </div>
  )
}
