import { CLINIC } from '../clinic.js'

/** The last thing the patient sees: what was sent, and what to do now. */
export default function Finished({ session, result, files, onLeave }) {
  const report = result.report

  return (
    <div className="done">
      <div className="card done-card">
        <div className="done-tick" aria-hidden="true">✓</div>
        <h1>Thank you{session.patient_name ? `, ${session.patient_name.split(' ')[0]}` : ''}</h1>
        <p>
          Your summary is waiting for {CLINIC.doctor}. Please take a seat — you will be
          called for {CLINIC.room}.
        </p>

        {files.length > 0 && (
          <p style={{ fontSize: 14.5 }}>
            {files.length} test report{files.length > 1 ? 's' : ''} attached and passed on with it.
          </p>
        )}

        {result.error && (
          <div className="notice warn" style={{ marginTop: 20, textAlign: 'left' }}>
            Your answers were saved, but the summary could not be written automatically:
            {' '}{result.error} Your doctor will still see the full conversation.
          </div>
        )}

        {report && (
          <div className="done-summary">
            <h4>What your doctor will read first</h4>
            <p style={{ margin: 0 }}>{report.one_line_summary}</p>
          </div>
        )}

        <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginTop: 26, flexWrap: 'wrap' }}>
          <button className="btn ghost" onClick={onLeave}>Start another check-in</button>
          <a className="btn" href={`#/doctor/${session.id}`}>Open the clinician view</a>
        </div>

        <p className="footnote" style={{ marginTop: 18, padding: 0 }}>
          Nothing here is a diagnosis. If you feel worse while waiting, tell reception
          or call {CLINIC.supportLine}.
        </p>
      </div>
    </div>
  )
}
