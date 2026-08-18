import { useState } from 'react'
import AttachmentViewer from '../components/AttachmentViewer.jsx'
import ReportAnalysis from '../components/ReportAnalysis.jsx'
import { fileUrl } from '../api.js'

const NOT_DISCUSSED = 'Not discussed'
const said = (value) => value && value !== NOT_DISCUSSED

function Section({ title, children, tone }) {
  return (
    <section className={`card section ${tone || ''}`}>
      <h3>{title}</h3>
      {children}
    </section>
  )
}

/** One patient's pre-appointment summary, laid out to be read top to bottom. */
export default function Chart({ id, data }) {
  const [open, setOpen] = useState(null)
  const [showTranscript, setShowTranscript] = useState(false)
  const report = data.report
  const attachments = data.attachments || []

  return (
    <div className="chart-inner">
      <header className="card chart-head">
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <span className={`chip ${report ? 'done' : 'pending'}`}>{report ? 'summary ready' : 'no report yet'}</span>
          {attachments.length > 0 && <span className="chip soon">{attachments.length} report{attachments.length > 1 ? 's' : ''} attached</span>}
          <span style={{ marginLeft: 'auto', fontSize: 13, color: 'var(--ink-3)' }}>
            {data.status === 'complete' ? 'Check-in complete' : 'Check-in still in progress'}
          </span>
        </div>

        <p className="one-liner">
          {report?.one_line_summary || 'No summary was written for this visit — the transcript below is the record.'}
        </p>

        <div className="facts">
          <div className="fact"><div className="k">Patient</div><div className="v">{report?.patient_name || data.patient_name || 'Unnamed'}</div></div>
          <div className="fact"><div className="k">Age / sex</div><div className="v">{report?.age_and_sex || '—'}</div></div>
          <div className="fact"><div className="k">Interviewed in</div><div className="v">{report?.interview_language || data.language || '—'}</div></div>
          <div className="fact"><div className="k">Messages</div><div className="v">{data.patient_turns ?? 0}</div></div>
        </div>
      </header>

      {/* Tests and the files themselves — the reason a doctor opens this page early. */}
      <Section title="Tests already done">
        {report?.tests_already_done?.length > 0 ? (
          <ul className="list-plain">
            {report.tests_already_done.map((test, index) => (
              <li key={index}>
                <div className="test-row">
                  <strong>{test.test}</strong>
                  <span className="when">{[test.when, test.where].filter(said).join(' · ')}</span>
                </div>
                {said(test.result_in_patients_words) && (
                  <div className="sub">Patient was told: {test.result_in_patients_words}</div>
                )}
                {said(test.report_available) && <div className="sub">Report: {test.report_available}</div>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="prose" style={{ color: 'var(--ink-3)' }}>
            {report ? 'None mentioned.' : 'No report yet.'}
          </p>
        )}
      </Section>

      <Section title={`Reports the patient attached${attachments.length ? ` (${attachments.length})` : ''}`}>
        {attachments.length === 0 ? (
          <p className="prose" style={{ color: 'var(--ink-3)' }}>Nothing attached at check-in.</p>
        ) : (
          <div className="attach-grid">
            {attachments.map((file) => (
              <button className="attach" key={file.id} onClick={() => setOpen(file)}>
                <span className="preview">
                  {file.content_type?.startsWith('image/')
                    ? <img src={fileUrl(id, file.id)} alt="" loading="lazy" />
                    : <span className="glyph">{(file.content_type || '').includes('pdf') ? 'PDF' : 'FILE'}</span>}
                </span>
                <span className="body">
                  <span className="k">{file.kind || 'Test report'}</span>
                  <span className="f" title={file.filename}>{file.filename}</span>
                </span>
              </button>
            ))}
          </div>
        )}
        <ReportAnalysis available={data.analysis_available} message={data.analysis_message} />
      </Section>

      {report && (
        <>
          <Section title="In the patient’s own words">
            <blockquote className="quote">{report.main_concern_in_patients_words}</blockquote>
          </Section>

          <Section title="Symptoms">
            {report.symptoms?.length ? report.symptoms.map((symptom, index) => (
              <article className="symptom" key={index}>
                <h4>{index + 1}. {symptom.problem}</h4>
                <dl>
                  <div className="pair"><dt>Where</dt><dd>{symptom.where_in_the_body}</dd></div>
                  <div className="pair"><dt>Started</dt><dd>{symptom.when_it_started}</dd></div>
                  <div className="pair"><dt>Since then</dt><dd>{symptom.how_it_has_changed}</dd></div>
                  <div className="pair"><dt>Pattern</dt><dd>{symptom.pattern}</dd></div>
                  <div className="pair"><dt>Severity</dt><dd>{symptom.severity_out_of_10}</dd></div>
                  <div className="pair"><dt>Worse with</dt><dd>{symptom.makes_it_worse}</dd></div>
                  <div className="pair"><dt>Better with</dt><dd>{symptom.makes_it_better}</dd></div>
                  <div className="pair"><dt>Alongside</dt><dd>{symptom.other_symptoms_with_it}</dd></div>
                </dl>
              </article>
            )) : <p className="prose">{NOT_DISCUSSED}</p>}
          </Section>

          <Section title="Timeline"><p className="prose">{report.timeline}</p></Section>
          <Section title="Already tried"><p className="prose">{report.already_tried}</p></Section>

          <Section title="Current medications">
            {report.current_medications?.length ? (
              <ul className="list-plain">
                {report.current_medications.map((drug, index) => (
                  <li key={index}>
                    <strong>{drug.name}</strong>
                    <div className="sub">{drug.dose_and_frequency} · for {drug.reason}</div>
                  </li>
                ))}
              </ul>
            ) : <p className="prose">{NOT_DISCUSSED}</p>}
          </Section>

          <Section title="Background">
            <ul className="list-plain">
              <li><strong>Medical history</strong><div className="sub">{report.relevant_medical_history}</div></li>
              <li><strong>Allergies</strong><div className="sub">{report.allergies}</div></li>
              <li><strong>Family history</strong><div className="sub">{report.family_history}</div></li>
              <li><strong>Lifestyle / social</strong><div className="sub">{report.lifestyle_and_social}</div></li>
            </ul>
          </Section>

          <Section title="What the patient wants to ask">
            <p className="prose">{report.patient_questions_for_doctor}</p>
          </Section>

          <Section title="Not established in the interview">
            <p className="prose">{report.information_gaps}</p>
          </Section>
        </>
      )}

      <Section title="Full transcript">
        <button className="btn quiet" onClick={() => setShowTranscript((on) => !on)}>
          {showTranscript ? 'Hide' : 'Show'} the conversation as it happened
        </button>
        {showTranscript && <pre className="transcript" style={{ marginTop: 12 }}>{data.transcript || 'No transcript.'}</pre>}
      </Section>

      <p className="footnote">
        Collected by an automated intake assistant from the patient’s own account. Not a
        clinical assessment, not verified, and contains no diagnosis.
      </p>

      {open && <AttachmentViewer sessionId={id} attachment={open} onClose={() => setOpen(null)} />}
    </div>
  )
}
