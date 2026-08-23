import { useEffect, useState } from 'react'
import { getLanguages, startSession } from '../api.js'
import { CLINIC } from '../clinic.js'

// A plausible slot for the demo: the next half hour, today.
function nextSlot() {
  const when = new Date()
  when.setMinutes(when.getMinutes() < 30 ? 30 : 60, 0, 0)
  return when.toLocaleString(undefined, {
    weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  })
}

export default function CheckIn({ health, clinic, clinicToken, onStarted }) {
  const [languages, setLanguages] = useState([])
  const [name, setName] = useState('')
  const [language, setLanguage] = useState('en')
  const [reportLanguage, setReportLanguage] = useState('en')
  const [consented, setConsented] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [sex, setSex] = useState('Male')
  const [age, setAge] = useState('')
  const [height, setHeight] = useState('')
  const [weight, setWeight] = useState('')
  const [mode, setMode] = useState('text')   // 'text' | 'voice'

  useEffect(() => { getLanguages().then(setLanguages).catch(() => setLanguages([])) }, [])

  async function begin(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const created = await startSession({
        patient_name: name.trim() || null,
        language,
        report_language: reportLanguage,
        sex,
        age: age.trim() || null,
        height: height.trim() || null,
        weight: weight.trim() || null,
        clinic_token: clinicToken,
      })
      onStarted({ ...created, voice: mode === 'voice' })
    } catch (failure) {
      setError(failure.message)
      setBusy(false)
    }
  }

  const keyMissing = health && health.key_configured === false

  return (
    <div className="checkin">
      <div className="checkin-inner">
        <div>
          <h1>Let’s get you ready for your appointment</h1>
          <p className="lede">
            A few questions before you see your clinician at {clinic.name}, in your own language and your
            own words. It takes about five minutes, and your answers go straight to your
            doctor as a one-page summary.
          </p>

          <form className="card checkin-form" onSubmit={begin}>
            <div className="field">
              <label htmlFor="name">Your name</label>
              <input
                id="name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="As it appears on your appointment letter"
                autoComplete="name"
              />
              <div className="hint">Optional — leave it blank if you would rather not say.</div>
            </div>

            <div className="field">
              <label htmlFor="sex">Sex</label>
              <select
                id="sex"
                value={sex}
                onChange={(e) => setSex(e.target.value)}
              >
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Other">Other</option>
                <option value="Declined">Prefer not to say</option>
              </select>
            </div>

            <div className="form-grid-3">
              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="age">Age</label>
                <input
                  id="age"
                  type="text"
                  value={age}
                  onChange={(e) => setAge(e.target.value)}
                  placeholder="e.g. 29"
                />
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="height">Height</label>
                <input
                  id="height"
                  type="text"
                  value={height}
                  onChange={(e) => setHeight(e.target.value)}
                  placeholder="e.g. 175 cm"
                />
              </div>

              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="weight">Weight</label>
                <input
                  id="weight"
                  type="text"
                  value={weight}
                  onChange={(e) => setWeight(e.target.value)}
                  placeholder="e.g. 70 kg"
                />
              </div>
            </div>

            <div className="field">
              <label>Which language would you like to talk in?</label>
              <div className="lang-grid">
                {languages.map((entry) => (
                  <button
                    type="button"
                    key={entry.code}
                    className={`lang-btn ${language === entry.code ? 'on' : ''}`}
                    onClick={() => setLanguage(entry.code)}
                    aria-pressed={language === entry.code}
                  >
                    <span className="native">{entry.native_name}</span>
                    <span className="english">{entry.english_name}</span>
                  </button>
                ))}
              </div>
              <div className="hint">
                You can switch language part-way through — the assistant will follow you.
              </div>
            </div>

            <div className="field">
              <label htmlFor="report-lang">Language for the doctor’s copy</label>
              <select
                id="report-lang"
                value={reportLanguage}
                onChange={(e) => setReportLanguage(e.target.value)}
              >
                {languages.map((entry) => (
                  <option key={entry.code} value={entry.code}>
                    {entry.english_name} — {entry.native_name}
                  </option>
                ))}
              </select>
              <div className="hint">
                Your summary is translated for the clinic; your own words are kept as you said them.
              </div>
            </div>

            <label className="consent">
              <input
                type="checkbox"
                checked={consented}
                onChange={(e) => setConsented(e.target.checked)}
              />
              <span>
                I understand this is an assistant collecting information for my doctor. It is
                not a doctor, it does not diagnose, and it cannot help in an emergency. What I
                write, and any reports I attach, are stored by the practice and shown to my
                clinician.
              </span>
            </label>

            {keyMissing && (
              <div className="notice bad" style={{ marginTop: 16 }}>
                The check-in service has no API key configured, so the assistant cannot reply
                yet. Ask reception, or set <code>GEMINI_API_KEY</code> in the server’s <code>.env</code>.
              </div>
            )}
            {error && <div className="notice bad" style={{ marginTop: 16 }}>{error}</div>}

            {health?.voice_enabled && (
              <div className="field" style={{ marginTop: 16 }}>
                <label>How would you like to answer?</label>
                <div className="mode-grid">
                  <button
                    type="button"
                    id="mode-text"
                    className={`mode-btn ${mode === 'text' ? 'on' : ''}`}
                    onClick={() => setMode('text')}
                    aria-pressed={mode === 'text'}
                  >
                    <span className="mode-icon">💬</span>
                    <span className="mode-label">Type</span>
                    <span className="mode-sub">Use the keyboard</span>
                  </button>
                  <button
                    type="button"
                    id="mode-voice"
                    className={`mode-btn ${mode === 'voice' ? 'on' : ''}`}
                    onClick={() => setMode('voice')}
                    aria-pressed={mode === 'voice'}
                  >
                    <span className="mode-icon">🎙️</span>
                    <span className="mode-label">Speak</span>
                    <span className="mode-sub">Use your microphone</span>
                  </button>
                </div>
              </div>
            )}

            <button className="btn" style={{ marginTop: 20, width: '100%' }} disabled={!consented || busy}>
              {busy ? <><span className="spinner" /> Starting…</> : 'Start check-in'}
            </button>
          </form>
        </div>

        <aside style={{ display: 'grid', gap: 18 }}>
          <div className="card appointment-card">
            <h3>Your clinic</h3>
            <div className="appointment-row"><span>Practice</span><span>{clinic.name}</span></div>
            <div className="appointment-row"><span>Time</span><span>{nextSlot()}</span></div>
          </div>

          <div className="card appointment-card">
            <h3>What happens next</h3>
            <ol className="steps">
              <li><span className="num">1</span><span>You answer a few questions about what’s bothering you.</span></li>
              <li><span className="num">2</span><span>If you’ve had any tests done, you can attach the reports.</span></li>
              <li><span className="num">3</span><span>You check the summary and correct anything that’s wrong.</span></li>
              <li><span className="num">4</span><span>Your doctor reads it before you walk in.</span></li>
            </ol>
          </div>

          <div className="card appointment-card">
            <h3>Have your reports handy</h3>
            <p style={{ margin: 0, fontSize: 14.5, color: 'var(--ink-2)' }}>
              Blood tests, scans, X-rays, discharge letters — anything from the last year that
              relates to why you’re here. A clear photo of the page is fine.
            </p>
          </div>

          <p className="footnote" style={{ padding: 0, textAlign: 'left' }}>
            If you feel very unwell right now, do not wait for this check-in. Call your local
            emergency number or the practice on {CLINIC.supportLine}.
          </p>
        </aside>
      </div>
    </div>
  )
}
