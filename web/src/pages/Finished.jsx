/** The last thing the patient sees: what was sent, and what to do now. */
export default function Finished({ session, result, files, onLeave }) {
  const report = result.report

  return (
    <div className="done">
      <div className="card done-card">
        <div className="done-tick" aria-hidden="true">✓</div>
        <h1>Thank you{session.patient_name ? `, ${session.patient_name.split(' ')[0]}` : ''}</h1>
        <p>
          Your answers are ready for the clinician at {session.clinic?.name || 'your clinic'}.
          Please take a seat and wait to be called.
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

        <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginTop: 26, flexWrap: 'wrap' }}>
          <button className="btn ghost" onClick={onLeave}>Start another check-in</button>
        </div>

        <p className="footnote" style={{ marginTop: 18, padding: 0 }}>
          Nothing here is a diagnosis. If you feel worse while waiting, tell reception
          or contact clinic staff immediately.
        </p>
      </div>
    </div>
  )
}
