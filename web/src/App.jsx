import { useEffect, useState } from 'react'
import { useHashRoute } from './useHashRoute.js'
import { getHealth } from './api.js'
import CheckIn from './pages/CheckIn.jsx'
import Consult from './pages/Consult.jsx'
import Doctor from './pages/Doctor.jsx'
import { CLINIC } from './clinic.js'

export default function App() {
  const [route, go] = useHashRoute()
  const [session, setSession] = useState(null)   // the visit currently in progress
  const [health, setHealth] = useState(null)

  // One call at boot tells us whether the server has an API key at all — worth
  // knowing before a patient types a paragraph into a chat that cannot answer.
  useEffect(() => { getHealth().then(setHealth).catch(() => setHealth({ ok: false })) }, [])

  const view = route[0] === 'doctor' ? 'doctor' : 'patient'

  let screen
  if (view === 'doctor') {
    screen = <Doctor selectedId={route[1] || null} onSelect={(id) => go(id ? `/doctor/${id}` : '/doctor')} />
  } else if (session) {
    screen = <Consult session={session} onLeave={() => { setSession(null); go('/') }} />
  } else {
    screen = <CheckIn health={health} onStarted={setSession} />
  }

  return (
    <div className="app">
      <header className="masthead">
        <a className="brand" href="#/">
          <span className="brand-mark" aria-hidden="true">✚</span>
          <span>
            <span className="brand-name">{CLINIC.name}</span>
            <span className="brand-sub">{CLINIC.tagline}</span>
          </span>
        </a>
        <span className="masthead-spacer" />
        {health && health.ok === false && (
          <span className="chip emergency" title="The intake server is not reachable">Server offline</span>
        )}
        <nav className="tabs">
          <a href="#/" className={view === 'patient' ? 'on' : ''}>Patient check-in</a>
          <a href="#/doctor" className={view === 'doctor' ? 'on' : ''}>Clinician view</a>
        </nav>
      </header>
      <main className="main">{screen}</main>
    </div>
  )
}
