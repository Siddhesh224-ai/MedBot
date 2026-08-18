import { useCallback, useEffect, useRef, useState } from 'react'
import { finishSession, streamTurn } from '../api.js'
import UploadRail from '../components/UploadRail.jsx'
import Finished from './Finished.jsx'
import { CLINIC } from '../clinic.js'

let counter = 0
const nextId = () => `m${++counter}`

export default function Consult({ session, onLeave }) {
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const [thinking, setThinking] = useState(false)
  const [uploadAsk, setUploadAsk] = useState(null)
  const [files, setFiles] = useState([])
  const [finished, setFinished] = useState(false)
  const [wrapUp, setWrapUp] = useState(null)     // the finish() result
  const [error, setError] = useState(null)

  const thread = useRef(null)
  const started = useRef(false)

  // --- one streaming turn, shared by open / reply / upload acknowledgement ---
  const runTurn = useCallback(async (path, body) => {
    setThinking(true)
    setError(null)
    // The bubble is created empty and filled as chunks land, which is what
    // makes the reply appear to be typed rather than to pop into existence.
    const id = nextId()
    let opened = false

    await streamTurn(path, {
      body,
      on: ({ event, data }) => {
        if (event === 'chunk') {
          if (!opened) {
            opened = true
            setMessages((all) => [...all, { id, role: 'bot', text: data.text }])
          } else {
            setMessages((all) => all.map((m) => (m.id === id ? { ...m, text: m.text + data.text } : m)))
          }
        } else if (event === 'upload_request') {
          setUploadAsk(data.tests || true)
          setMessages((all) => [
            ...all,
            { id: nextId(), role: 'event', text: 'Upload panel opened — attach your report on the right' },
          ])
        } else if (event === 'done') {
          if (data.finished) setFinished(true)
        } else if (event === 'error') {
          setError(data.message)
        }
      },
    }).catch((failure) => setError(failure.message))

    setThinking(false)
  }, [])

  // The greeting. StrictMode mounts twice in development; the ref keeps the
  // patient from being greeted twice by two competing streams.
  useEffect(() => {
    if (started.current) return
    started.current = true
    runTurn(`/sessions/${session.id}/open`)
  }, [session.id, runTurn])

  useEffect(() => {
    const box = thread.current
    if (box) box.scrollTop = box.scrollHeight
  }, [messages, thinking])

  // When the interviewer says it is done, write the report for the doctor.
  useEffect(() => {
    if (!finished || wrapUp) return
    let cancelled = false
    finishSession(session.id)
      .then((result) => { if (!cancelled) setWrapUp(result) })
      .catch((failure) => { if (!cancelled) setWrapUp({ error: failure.message }) })
    return () => { cancelled = true }
  }, [finished, wrapUp, session.id])

  function send(event) {
    event?.preventDefault()
    const text = draft.trim()
    if (!text || thinking || finished) return
    setDraft('')
    setMessages((all) => [...all, { id: nextId(), role: 'me', text }])
    runTurn(`/sessions/${session.id}/messages`, { text })
  }

  function onUploaded(saved) {
    setFiles((all) => [...all, ...saved])
    setUploadAsk(null)
    setMessages((all) => [
      ...all,
      {
        id: nextId(),
        role: 'event',
        text: saved.length === 1
          ? `Attached ${saved[0].filename}`
          : `Attached ${saved.length} reports`,
      },
    ])
    // Tell the interviewer, so it stops asking and moves on to the result.
    if (!thinking && !finished) runTurn(`/sessions/${session.id}/attachments/acknowledge`)
  }

  function endEarly() {
    if (!window.confirm('Finish now? Your doctor gets a summary of what you have told us so far.')) return
    setFinished(true)
  }

  if (wrapUp) {
    return <Finished session={session} result={wrapUp} files={files} onLeave={onLeave} />
  }

  const closing = finished && !wrapUp

  return (
    <div className="consult">
      <div className="thread-wrap">
        <div className="thread-head">
          <span className="dot" aria-hidden="true" />
          <span className="who">
            Intake assistant
            <small>Preparing your notes for {CLINIC.doctor} · not a doctor, does not diagnose</small>
          </span>
          <span className="masthead-spacer" />
          {files.length > 0 && (
            <span className="chip soon">{files.length} report{files.length > 1 ? 's' : ''} attached</span>
          )}
          <span className="chip pending">{session.language_name || session.language}</span>
        </div>

        <div className="thread" ref={thread}>
          <div className="thread-inner">
            {messages.map((message) =>
              message.role === 'event' ? (
                <div className="event-line" key={message.id}>{message.text}</div>
              ) : (
                <div className={`msg ${message.role === 'me' ? 'me' : 'bot'}`} key={message.id}>
                  <span className="avatar" aria-hidden="true">{message.role === 'me' ? 'You' : '✚'}</span>
                  <div className="bubble">{message.text}</div>
                </div>
              ),
            )}

            {thinking && (
              <div className="msg bot">
                <span className="avatar" aria-hidden="true">✚</span>
                <div className="bubble">
                  <span className="typing"><i /><i /><i /></span>
                </div>
              </div>
            )}

            {closing && (
              <div className="event-line"><span className="spinner" /> Writing the summary for your doctor…</div>
            )}

            {error && <div className="notice bad">{error}</div>}
          </div>
        </div>

        <form className="composer" onSubmit={send}>
          <div className="composer-inner">
            <div className="composer-row">
              <textarea
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  // Enter sends, Shift+Enter breaks the line — what everyone
                  // expects from a chat box, and what a phone keyboard does.
                  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() }
                }}
                placeholder={finished ? 'This check-in is complete.' : 'Type your answer…'}
                rows={1}
                disabled={finished}
                autoFocus
                aria-label="Your answer"
              />
              <button className="send" disabled={!draft.trim() || thinking || finished} aria-label="Send">
                ➤
              </button>
            </div>
            <div className="composer-foot">
              <span>Take your time. Everyday words are perfect — no medical terms needed.</span>
              <button type="button" onClick={endEarly} disabled={finished}>Finish early</button>
            </div>
          </div>
        </form>
      </div>

      <UploadRail
        sessionId={session.id}
        files={files}
        asked={uploadAsk}
        disabled={finished}
        onUploaded={onUploaded}
        onRemoved={(id) => setFiles((all) => all.filter((f) => f.id !== id))}
      />
    </div>
  )
}
