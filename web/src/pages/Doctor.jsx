import { useEffect, useState } from 'react'
import { getDoctorSession, getQueue } from '../api.js'
import Chart from './Chart.jsx'

const REFRESH_MS = 15000

function when(value) {
  if (!value) return '—'
  const at = new Date(value)
  if (Number.isNaN(at.getTime())) return value
  const minutes = Math.round((Date.now() - at.getTime()) / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`
  return at.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}

export default function Doctor({ selectedId, onSelect }) {
  const [queue, setQueue] = useState([])
  const [chart, setChart] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  // The queue is a waiting room: it has to keep up with people checking in
  // while the doctor is reading someone else's notes.
  useEffect(() => {
    let alive = true
    const load = () => getQueue()
      .then((rows) => { if (alive) { setQueue(rows); setError(null) } })
      .catch((failure) => { if (alive) setError(failure.message) })
      .finally(() => { if (alive) setLoading(false) })
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => { alive = false; clearInterval(timer) }
  }, [])

  useEffect(() => {
    if (!selectedId) { setChart(null); return }
    let alive = true
    setChart(null)
    getDoctorSession(selectedId)
      .then((data) => { if (alive) setChart(data) })
      .catch((failure) => { if (alive) setChart({ error: failure.message }) })
    return () => { alive = false }
  }, [selectedId])

  const waiting = queue.filter((row) => row.status !== 'complete').length

  return (
    <div className="doctor">
      <div className="queue">
        <div className="queue-head">
          <h2>Waiting list</h2>
          <p>
            {loading ? 'Loading…' : `${queue.length} check-in${queue.length === 1 ? '' : 's'}`}
            {waiting > 0 && ` · ${waiting} still talking`}
          </p>
        </div>

        {error && <div className="notice bad" style={{ margin: 14 }}>{error}</div>}

        {!loading && queue.length === 0 && (
          <div style={{ padding: '30px 18px', color: 'var(--ink-3)', fontSize: 14 }}>
            No one has checked in yet. Open the patient view and complete a check-in — it
            will appear here.
          </div>
        )}

        {queue.map((row) => (
          <button
            key={row.id}
            className={`queue-item ${row.id === selectedId ? 'on' : ''}`}
            onClick={() => onSelect(row.id)}
          >
            <span className="top">
              <span className="name">{row.patient_name}</span>
              <span className={`chip ${row.status === 'complete' ? 'done' : 'pending'}`}>
                {row.status === 'complete' ? 'ready' : 'in progress'}
              </span>
            </span>
            <span className="summary">
              {row.summary || (row.status === 'complete'
                ? 'Summary unavailable — the transcript is there.'
                : 'Still answering questions…')}
            </span>
            <span className="marks">
              <span className="mark">{when(row.saved_at || row.started_at)}</span>
              {row.attachment_count > 0 && (
                <span className="mark">📎 {row.attachment_count} report{row.attachment_count > 1 ? 's' : ''}</span>
              )}
              {row.language && <span className="mark">{row.language.toUpperCase()}</span>}
            </span>
          </button>
        ))}
      </div>

      <div className="chart">
        {!selectedId && (
          <div className="empty">
            <div>
              <div className="big" aria-hidden="true">🗂</div>
              Pick a patient from the waiting list to read their pre-appointment summary.
            </div>
          </div>
        )}
        {selectedId && !chart && <div className="empty"><span className="spinner" /></div>}
        {chart?.error && <div className="notice bad">{chart.error}</div>}
        {chart && !chart.error && <Chart id={selectedId} data={chart} />}
      </div>
    </div>
  )
}
