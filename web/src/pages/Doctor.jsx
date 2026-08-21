import { useEffect, useState } from 'react'
import { clinicQrImageUrl, getClinicQr, getDoctorSession, getQueue, rotateClinicQr } from '../api.js'
import Chart from './Chart.jsx'

const REFRESH_MS = 15000

function when(value) {
  if (!value) return '—'
  const at = new Date(value)
  const minutes = Math.max(0, Math.round((Date.now() - at.getTime()) / 60000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  return `${Math.round(minutes / 60)} h ago`
}

function statusLabel(status) {
  return ({ READY_FOR_DOCTOR: 'ready', SUMMARY_PENDING: 'summary pending', INTAKE_IN_PROGRESS: 'talking', WITH_DOCTOR: 'with doctor', COMPLETED: 'complete' })[status] || status.toLowerCase()
}

export default function Doctor({ auth, selectedId, onSelect, onUnauthorized }) {
  const [queue, setQueue] = useState([])
  const [chart, setChart] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [showQr, setShowQr] = useState(false)
  const [qr, setQr] = useState(null)

  useEffect(() => {
    let alive = true
    const load = () => getQueue()
      .then((rows) => { if (alive) { setQueue(rows); setError(null) } })
      .catch((failure) => { if (alive) { if (failure.status === 401) onUnauthorized(); else setError(failure.message) } })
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
      .catch((failure) => { if (alive) { if (failure.status === 401) onUnauthorized(); else setChart({ error: failure.message }) } })
    return () => { alive = false }
  }, [selectedId, onUnauthorized])

  async function openQr() {
    setShowQr(true)
    try { setQr(await getClinicQr()) } catch (failure) { setError(failure.message) }
  }

  async function rotateQr() {
    if (!window.confirm('Replace the waiting-room QR? The currently printed code will stop working immediately.')) return
    try { setQr(await rotateClinicQr()) } catch (failure) { setError(failure.message) }
  }

  const talking = queue.filter((row) => row.status === 'INTAKE_IN_PROGRESS').length

  return (
    <div className="doctor-shell">
      <div className="doctor-toolbar">
        <div><strong>{auth.clinic.name}</strong><span>{queue.length} visits · {talking} still talking</span></div>
        <button className="btn ghost small" onClick={openQr}>Waiting-room QR</button>
      </div>
      <div className="doctor">
        <aside className="queue">
          <div className="queue-head"><h2>Waiting list</h2><p>Arrival order · updates automatically</p></div>
          {error && <div className="notice bad" style={{ margin: 14 }}>{error}</div>}
          {!loading && queue.length === 0 && <div className="queue-empty">No patients have checked in through this clinic’s QR yet.</div>}
          {queue.map((row) => (
            <button key={row.encounter_id} className={`queue-item ${String(row.encounter_id) === String(selectedId) ? 'on' : ''}`} onClick={() => onSelect(row.encounter_id)}>
              <span className="top"><span className="name">{row.patient_name || 'Unnamed patient'}</span><span className={`chip ${row.status === 'READY_FOR_DOCTOR' ? 'done' : 'pending'}`}>{statusLabel(row.status)}</span></span>
              <span className="summary">{row.chief_complaint || (row.status === 'INTAKE_IN_PROGRESS' ? 'Check-in in progress…' : 'Chief complaint not recorded')}</span>
              <span className="marks"><span className="mark">{when(row.started_at)}</span>{row.age && <span className="mark">{row.age}{row.sex ? ` · ${row.sex}` : ''}</span>}{row.attachment_count > 0 && <span className="mark">📎 {row.attachment_count}</span>}{row.has_urgent_red_flag && <span className="mark urgent-mark">Attention observation</span>}</span>
            </button>
          ))}
        </aside>
        <section className="chart">
          {!selectedId && <div className="empty">Choose a patient to open the 30-second clinical handoff.</div>}
          {selectedId && !chart && <div className="empty"><span className="spinner" /></div>}
          {chart?.error && <div className="notice bad">{chart.error}</div>}
          {chart && !chart.error && <Chart id={selectedId} data={chart} />}
        </section>
      </div>

      {showQr && <div className="viewer" onClick={() => setShowQr(false)} role="dialog" aria-modal="true">
        <div className="card qr-dialog" onClick={(event) => event.stopPropagation()}>
          <h2>Waiting-room QR</h2>
          <p>Patients who scan this code are assigned only to {auth.clinic.name}.</p>
          {qr && <><img src={`${clinicQrImageUrl()}?v=${encodeURIComponent(qr.rotated_at)}`} alt="Clinic check-in QR code" /><code>{qr.url}</code></>}
          <div className="qr-actions"><a className="btn" href={clinicQrImageUrl()} download={`${auth.clinic.slug}-qr.png`}>Download PNG</a><button className="btn ghost" onClick={rotateQr}>Replace QR</button><button className="btn quiet" onClick={() => setShowQr(false)}>Close</button></div>
        </div>
      </div>}
    </div>
  )
}
