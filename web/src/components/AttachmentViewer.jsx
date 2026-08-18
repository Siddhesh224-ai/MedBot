import { fileUrl } from '../api.js'

/** Full-screen look at one of the patient's own documents. */
export default function AttachmentViewer({ sessionId, attachment, onClose }) {
  const url = fileUrl(sessionId, attachment.id)
  const type = attachment.content_type || ''

  return (
    <div className="viewer" onClick={onClose} role="dialog" aria-modal="true" aria-label={attachment.filename}>
      <div className="viewer-bar" onClick={(e) => e.stopPropagation()}>
        <span className="t">{attachment.kind || 'Test report'}</span>
        <span className="s">{attachment.filename}</span>
        <span className="grow" />
        <a href={url} target="_blank" rel="noreferrer">Open in a new tab</a>
        <a href={url} download={attachment.filename}>Download</a>
        <button onClick={onClose}>Close</button>
      </div>
      <div className="viewer-body" onClick={(e) => e.stopPropagation()}>
        {type.startsWith('image/') && <img src={url} alt={attachment.filename} />}
        {type === 'application/pdf' && <iframe src={url} title={attachment.filename} />}
        {type === 'text/plain' && <TextFile url={url} />}
        {!type.startsWith('image/') && type !== 'application/pdf' && type !== 'text/plain' && (
          <p style={{ padding: 40 }}>
            This file type cannot be previewed. <a href={url} download>Download it</a> instead.
          </p>
        )}
      </div>
    </div>
  )
}

function TextFile({ url }) {
  return <iframe src={url} title="Report text" />
}
