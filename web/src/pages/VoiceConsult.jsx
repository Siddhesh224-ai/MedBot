import { useCallback, useEffect, useRef, useState } from 'react'
import { finishSession, streamTurn, transcribeAudio, synthesizeText } from '../api.js'
import UploadRail from '../components/UploadRail.jsx'
import Finished from './Finished.jsx'
import { CLINIC } from '../clinic.js'

let counter = 0
const nextId = () => `vm${++counter}`

/**
 * VoiceConsult mirrors Consult.jsx in all business logic — same runTurn / send
 * / onUploaded / endEarly — but replaces the textarea composer with a mic
 * button and plays each bot reply as audio.
 *
 * Audio flow:
 *   record → POST /transcribe → show text bubble → POST /messages (SSE)
 *   → accumulate full reply text → POST /synthesize → play MP3 via Web Audio
 *   → mic re-activates for the next turn automatically
 */
export default function VoiceConsult({ session, onLeave }) {
  const [messages, setMessages] = useState([])
  const [thinking, setThinking] = useState(false)
  const [uploadAsk, setUploadAsk] = useState(null)
  const [files, setFiles] = useState([])
  const [finished, setFinished] = useState(false)
  const [wrapUp, setWrapUp] = useState(null)
  const [error, setError] = useState(null)

  // Voice-specific state
  const [recording, setRecording] = useState(false)    // mic is active
  const [transcribing, setTranscribing] = useState(false) // STT in flight
  const [playing, setPlaying] = useState(false)           // TTS audio is playing
  const [audioUnlocked, setAudioUnlocked] = useState(false) // first play gesture done

  const thread = useRef(null)
  const started = useRef(false)
  const mediaRecorder = useRef(null)
  const audioChunks = useRef([])
  const audioCtx = useRef(null)
  const currentSource = useRef(null)

  // --- Audio context (lazy, needs a user gesture to avoid autoplay blocks) --
  function getAudioCtx() {
    if (!audioCtx.current) {
      audioCtx.current = new (window.AudioContext || window.webkitAudioContext)()
    }
    return audioCtx.current
  }

  // --- Play MP3 ArrayBuffer via Web Audio API --------------------------------
  async function playAudio(arrayBuffer) {
    setPlaying(true)
    try {
      const ctx = getAudioCtx()
      const decoded = await ctx.decodeAudioData(arrayBuffer)
      const source = ctx.createBufferSource()
      source.buffer = decoded
      source.connect(ctx.destination)
      currentSource.current = source
      await new Promise((resolve) => {
        source.onended = resolve
        source.start()
      })
    } catch (err) {
      console.warn('Audio playback failed:', err)
    } finally {
      setPlaying(false)
      currentSource.current = null
    }
  }

  // --- Synthesize and play the bot's full reply -----------------------------
  async function speakReply(text) {
    if (!text.trim()) return
    try {
      const buffer = await synthesizeText(session.id, text, session.language || 'en')
      await playAudio(buffer)
    } catch (err) {
      setError(`Voice playback failed: ${err.message}`)
    }
  }

  // --- One streaming turn (identical logic to Consult.jsx) ------------------
  const runTurn = useCallback(async (path, body, opts = {}) => {
    setThinking(true)
    setError(null)
    const id = nextId()
    let opened = false
    let fullReply = ''

    await streamTurn(path, {
      body,
      on: ({ event, data }) => {
        if (event === 'chunk') {
          fullReply += data.text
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

    // Speak the bot's reply unless caller opts out (e.g. after recording fails)
    if (opts.speak !== false && fullReply) {
      await speakReply(fullReply)
    }
  }, [session.id, session.language]) // eslint-disable-line react-hooks/exhaustive-deps

  // --- Greeting -------------------------------------------------------------
  useEffect(() => {
    if (started.current) return
    started.current = true
    runTurn(`/sessions/${session.id}/open`, undefined, { speak: audioUnlocked })
  }, [session.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // Auto-scroll
  useEffect(() => {
    const box = thread.current
    if (box) box.scrollTop = box.scrollHeight
  }, [messages, thinking])

  // Finish → write SOAP report
  useEffect(() => {
    if (!finished || wrapUp) return
    let cancelled = false
    finishSession(session.id)
      .then((result) => { if (!cancelled) setWrapUp(result) })
      .catch((failure) => { if (!cancelled) setWrapUp({ error: failure.message }) })
    return () => { cancelled = true }
  }, [finished, wrapUp, session.id])

  // --- Microphone controls --------------------------------------------------
  async function startRecording() {
    if (recording || thinking || playing || finished) return
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      audioChunks.current = []
      const mr = new MediaRecorder(stream, { mimeType: 'audio/webm;codecs=opus' })
      mr.ondataavailable = (e) => { if (e.data.size > 0) audioChunks.current.push(e.data) }
      mr.onstop = handleRecordingStop
      mr.start()
      mediaRecorder.current = mr
      setRecording(true)
    } catch (err) {
      setError(`Microphone access denied: ${err.message}`)
    }
  }

  function stopRecording() {
    if (!recording || !mediaRecorder.current) return
    mediaRecorder.current.stop()
    mediaRecorder.current.stream.getTracks().forEach((t) => t.stop())
    setRecording(false)
  }

  async function handleRecordingStop() {
    const blob = new Blob(audioChunks.current, { type: 'audio/webm;codecs=opus' })
    audioChunks.current = []
    setTranscribing(true)
    try {
      const text = await transcribeAudio(session.id, blob)
      if (!text.trim()) {
        setError('Nothing was captured — please try again.')
        setTranscribing(false)
        return
      }
      setMessages((all) => [...all, { id: nextId(), role: 'me', text }])
      setTranscribing(false)
      await runTurn(`/sessions/${session.id}/messages`, { text }, { speak: true })
    } catch (err) {
      setError(err.message)
      setTranscribing(false)
    }
  }

  function toggleMic() {
    // First tap also unlocks the AudioContext so autoplay works from then on
    if (!audioUnlocked) {
      getAudioCtx().resume()
      setAudioUnlocked(true)
    }
    if (recording) stopRecording()
    else startRecording()
  }

  function endEarly() {
    if (!window.confirm('Finish now? Your doctor gets a summary of what you have told us so far.')) return
    setFinished(true)
  }

  if (wrapUp) {
    return <Finished session={session} result={wrapUp} files={files} onLeave={onLeave} />
  }

  const closing = finished && !wrapUp
  const micBusy = thinking || transcribing || playing

  // Determine mic button label
  let micLabel = 'Hold to speak'
  if (recording) micLabel = 'Recording… tap to stop'
  else if (transcribing) micLabel = 'Transcribing…'
  else if (thinking) micLabel = 'Thinking…'
  else if (playing) micLabel = 'Speaking…'
  else if (finished) micLabel = 'Check-in complete'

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
          <span className="chip voice-chip">🎙️ Voice</span>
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

            {(thinking || transcribing) && (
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

        {/* Voice composer */}
        <div className="voice-composer">
          <div className="voice-composer-inner">
            <div className="voice-status">{micLabel}</div>

            <button
              id="mic-btn"
              className={`mic-btn ${recording ? 'recording' : ''} ${playing ? 'playing' : ''}`}
              onClick={toggleMic}
              disabled={micBusy && !recording}
              aria-label={recording ? 'Stop recording' : 'Start recording'}
            >
              {playing ? (
                /* sound wave icon while TTS plays */
                <svg viewBox="0 0 24 24" fill="currentColor" width="32" height="32">
                  <rect x="2" y="7" width="3" height="10" rx="1.5"/>
                  <rect x="7" y="3" width="3" height="18" rx="1.5"/>
                  <rect x="12" y="6" width="3" height="12" rx="1.5"/>
                  <rect x="17" y="4" width="3" height="16" rx="1.5"/>
                </svg>
              ) : (
                /* microphone icon */
                <svg viewBox="0 0 24 24" fill="currentColor" width="32" height="32">
                  <path d="M12 1a4 4 0 0 1 4 4v7a4 4 0 0 1-8 0V5a4 4 0 0 1 4-4z"/>
                  <path d="M19 10v2a7 7 0 0 1-14 0v-2H3v2a9 9 0 0 0 8 8.94V23h2v-2.06A9 9 0 0 0 21 12v-2h-2z"/>
                </svg>
              )}
            </button>

            <div className="composer-foot" style={{ justifyContent: 'center' }}>
              <button type="button" onClick={endEarly} disabled={finished}>Finish early</button>
            </div>
          </div>
        </div>
      </div>

      <UploadRail
        sessionId={session.id}
        files={files}
        asked={uploadAsk}
        disabled={finished}
        onUploaded={(saved) => {
          setFiles((all) => [...all, ...saved])
          setUploadAsk(null)
          setMessages((all) => [
            ...all,
            {
              id: nextId(),
              role: 'event',
              text: saved.length === 1 ? `Attached ${saved[0].filename}` : `Attached ${saved.length} reports`,
            },
          ])
          if (!thinking && !finished) runTurn(`/sessions/${session.id}/attachments/acknowledge`, undefined, { speak: true })
        }}
        onRemoved={(id) => setFiles((all) => all.filter((f) => f.id !== id))}
      />
    </div>
  )
}
