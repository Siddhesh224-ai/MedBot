/**
 * The slot where an automated reading of an uploaded report would go.
 *
 * **Future scope.** The server answers `not_implemented` for every attachment
 * today (see medbot/analysis.py), and this renders that answer honestly rather
 * than hiding the gap or, worse, showing an empty panel that looks like a
 * finding of "nothing abnormal". A blank result and an unread file must never
 * look the same to a clinician.
 */
export default function ReportAnalysis({ available, message }) {
  if (available) {
    // Reached only once analyse() is implemented and AVAILABLE flips to True.
    return null
  }

  return (
    <div className="future">
      <span className="tag">Planned · not yet implemented</span>
      <p><strong>Automated reading of attached reports.</strong> {message}</p>
      <p style={{ marginBottom: 6 }}>When it ships it would, for each file:</p>
      <ul>
        <li>pull out the measurements, with the units and the lab’s own reference range;</li>
        <li>mark which values the report itself flags as outside that range;</li>
        <li>quote the reporting clinician’s conclusion verbatim;</li>
        <li>show the page each number came from, so you can check it in one glance;</li>
        <li>say plainly what it could not read, rather than guessing.</li>
      </ul>
      <p style={{ margin: '8px 0 0', fontSize: 13 }}>
        It would not interpret and it would not diagnose — that stays with you.
      </p>
    </div>
  )
}
