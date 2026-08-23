import { useEffect, useState } from 'react'
import { useHashRoute } from './useHashRoute.js'
import { getClinicFromQr, getCurrentClinic, getHealth, logoutClinic } from './api.js'
import CheckIn from './pages/CheckIn.jsx'
import Consult from './pages/Consult.jsx'
import VoiceConsult from './pages/VoiceConsult.jsx'
import Doctor from './pages/Doctor.jsx'
import Login from './pages/Login.jsx'

function ScanPrompt({ error }) {
  return (
    <div className="login-page">
      <div className="card scan-card">
        <span className="brand-mark" aria-hidden="true">✚</span>
        <h1>{error ? 'This QR code is not active' : 'Scan your clinic’s QR code'}</h1>
        <p>{error || 'Use the QR code displayed in the waiting room to begin a private check-in.'}</p>
      </div>
    </div>
  )
}

export default function App() {
  const [route, go] = useHashRoute()
  const [session, setSession] = useState(null)
  const [health, setHealth] = useState(null)
  const [clinic, setClinic] = useState(null)
  const [clinicError, setClinicError] = useState(null)
  const [auth, setAuth] = useState(undefined)

  const isDoctor = route[0] === 'doctor'
  const clinicToken = route[0] === 'c' ? route[1] : null

  useEffect(() => { getHealth().then(setHealth).catch(() => setHealth({ ok: false })) }, [])
  useEffect(() => {
    if (!clinicToken) { setClinic(null); setClinicError(null); return }
    getClinicFromQr(clinicToken)
      .then((value) => { setClinic(value); setClinicError(null) })
      .catch((failure) => { setClinic(null); setClinicError(failure.message) })
  }, [clinicToken])
  useEffect(() => {
    if (!isDoctor) return
    setAuth(undefined)
    getCurrentClinic().then(setAuth).catch(() => setAuth(null))
  }, [isDoctor])

  async function signOut() {
    try { await logoutClinic() } finally { setAuth(null); go('/doctor') }
  }

  let screen
  if (isDoctor) {
    if (auth === undefined) screen = <div className="empty"><span className="spinner" /></div>
    else if (!auth) screen = <Login onLoggedIn={setAuth} />
    else screen = <Doctor auth={auth} onUnauthorized={() => setAuth(null)} selectedId={route[1] || null} onSelect={(id) => go(id ? `/doctor/${id}` : '/doctor')} />
  } else if (session) {
    const leaveUrl = `/c/${clinicToken}`
    const onLeave = () => { setSession(null); go(leaveUrl) }
    screen = session.voice
      ? <VoiceConsult session={session} onLeave={onLeave} />
      : <Consult session={session} onLeave={onLeave} />
  } else if (clinicToken && clinic) {
    screen = <CheckIn health={health} clinic={clinic} clinicToken={clinicToken} onStarted={setSession} />
  } else {
    screen = <ScanPrompt error={clinicError} />
  }

  const brand = isDoctor ? auth?.clinic?.name || 'Clinic dashboard' : clinic?.name || 'Medical check-in'
  return (
    <div className="app">
      <header className="masthead">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">✚</span>
          <span><span className="brand-name">{brand}</span><span className="brand-sub">Pre-appointment intake</span></span>
        </span>
        <span className="masthead-spacer" />
        {health && health.ok === false && <span className="chip emergency">Server offline</span>}
        {isDoctor && auth && <button className="btn ghost small" onClick={signOut}>Sign out</button>}
        {!isDoctor && <a className="btn ghost small" href="#/doctor">Clinic login</a>}
      </header>
      <main className="main">{screen}</main>
    </div>
  )
}
