import { useRef, useState } from 'react'
import { deleteReport, uploadReport } from '../api.js'
import { REPORT_KINDS } from '../clinic.js'

const MAX_MB = 20

function extensionOf(name) {
  const dot = name.lastIndexOf('.')
  return dot === -1 ? 'FILE' : name.slice(dot + 1).toUpperCase().slice(0, 4)
}

function sizeOf(bytes) {
  return bytes < 1_000_000 ? `${Math.max(1, Math.round(bytes / 1000))} KB` : `${(bytes / 1_000_000).toFixed(1)} MB`
}

/**
 * The upload rail: "have you had any tests done — can I see them?"
 *
 * It is always available, because a patient may remember a report at any point,
 * but it makes itself loud when the interviewer has actually asked (`asked`),
 * which is the moment most people will act on.
 */
export default function UploadRail({ sessionId, files, asked, disabled, onUploaded, onRemoved }) {
  const [kind, setKind] = useState(REPORT_KINDS[0])
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const picker = useRef(null)

  async function accept(list) {
    const chosen = Array.from(list || [])
    if (!chosen.length) return
    setError(null)
    setBusy(true)
    const saved = []
    for (const file of chosen) {
      if (file.size > MAX_MB * 1_000_000) {
        setError(`“${file.name}” is larger than ${MAX_MB} MB. Try photographing one page at a time.`)
        continue
      }
      try {
        saved.push(await uploadReport(sessionId, file, kind))
      } catch (failure) {
        setError(failure.message)
      }
    }
    setBusy(false)
    if (saved.length) onUploaded(saved)
    if (picker.current) picker.current.value = ''
  }

  async function drop(id) {
    try {
      await deleteReport(sessionId, id)
      onRemoved(id)
    } catch (failure) {
      setError(failure.message)
    }
  }

  return (
    <aside className="rail">
      <h3>Your test reports</h3>
      <p className="rail-sub">
        Had any blood tests, scans or X-rays? Attach them and your doctor will have them
        in front of them.
      </p>

      {asked && (
        <div className="rail-asked">
          <strong>The assistant asked for this</strong>
          {asked === true ? 'Attach the report you mentioned.' : `About: ${asked}`}
        </div>
      )}

      <div className="kind-row" role="group" aria-label="What kind of report is this?">
        {REPORT_KINDS.map((option) => (
          <button
            key={option}
            type="button"
            className={kind === option ? 'on' : ''}
            onClick={() => setKind(option)}
          >
            {option}
          </button>
        ))}
      </div>

      <div
        className={`drop ${over ? 'over' : ''}`}
        onClick={() => !disabled && picker.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (!disabled) accept(e.dataTransfer.files) }}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') picker.current?.click() }}
        aria-disabled={disabled}
      >
        <div className="big" aria-hidden="true">{busy ? <span className="spinner" /> : '📄'}</div>
        <div className="title">{busy ? 'Uploading…' : `Attach a ${kind.toLowerCase()}`}</div>
        <div className="sub">Drag a file here, or tap to choose · PDF, photo or text · up to {MAX_MB} MB</div>
        <input
          ref={picker}
          type="file"
          multiple
          accept=".pdf,.png,.jpg,.jpeg,.webp,.heic,.txt,image/*,application/pdf"
          onChange={(e) => accept(e.target.files)}
          disabled={disabled}
        />
      </div>

      {error && <div className="notice bad" style={{ marginTop: 12 }}>{error}</div>}

      {files.length > 0 && (
        <ul className="files">
          {files.map((file) => (
            <li className="file" key={file.id}>
              <span className="icon" aria-hidden="true">{extensionOf(file.filename)}</span>
              <span className="meta">
                <span className="name" title={file.filename}>{file.filename}</span>
                <span className="sub">{file.kind || 'Test report'} · {sizeOf(file.size_bytes)}</span>
              </span>
              {!disabled && (
                <button className="x" onClick={() => drop(file.id)} aria-label={`Remove ${file.filename}`}>×</button>
              )}
            </li>
          ))}
        </ul>
      )}

      <div className="rail-foot">
        Files stay with this visit and are shown only to your clinician. Nobody reads them
        automatically — your doctor opens them.
      </div>
    </aside>
  )
}
