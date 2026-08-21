import { useState } from 'react'
import { loginClinic } from '../api.js'

export default function Login({ onLoggedIn }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onLoggedIn(await loginClinic(email, password))
    } catch (failure) {
      setError(failure.message)
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <form className="card login-card" onSubmit={submit}>
        <span className="brand-mark" aria-hidden="true">✚</span>
        <div>
          <h1>Clinic sign in</h1>
          <p>Open your clinic’s private waiting list and patient handoffs.</p>
        </div>
        <div className="field">
          <label htmlFor="clinic-email">Email</label>
          <input id="clinic-email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="clinic-password">Password</label>
          <input id="clinic-password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        {error && <div className="notice bad">{error}</div>}
        <button className="btn" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </div>
  )
}
