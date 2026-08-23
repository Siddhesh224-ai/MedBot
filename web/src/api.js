// Everything that talks to the Python server lives here, so no component has
// to know a URL or how server-sent events are framed.

async function request(path, options = {}) {
  const csrf = document.cookie.split('; ').find((row) => row.startsWith('medbot_csrf='))?.split('=')[1]
  const headers = options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }
  if (csrf && !['GET', 'HEAD'].includes((options.method || 'GET').toUpperCase())) {
    headers['X-CSRF-Token'] = decodeURIComponent(csrf)
  }
  const response = await fetch(`/api${path}`, {
    credentials: 'same-origin',
    headers,
    ...options,
  })
  if (!response.ok) {
    // FastAPI puts the human-readable reason in `detail`. Everything the user
    // sees on a failure comes from there, so it is worth digging out.
    let detail = `Request failed (${response.status})`
    try {
      const body = await response.json()
      if (body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* a non-JSON error body: keep the status line */
    }
    const error = new Error(detail)
    error.status = response.status
    throw error
  }
  return response.status === 204 ? null : response.json()
}

export const getHealth = () => request('/health')
export const getLanguages = () => request('/languages')
export const getClinicFromQr = (token) => request(`/public/clinics/${encodeURIComponent(token)}`)

export const startSession = (payload) =>
  request('/sessions', { method: 'POST', body: JSON.stringify(payload) })

export const detectLanguage = (id, text) =>
  request(`/sessions/${id}/detect-language`, { method: 'POST', body: JSON.stringify({ text }) })

export const finishSession = (id) => request(`/sessions/${id}/finish`, { method: 'POST' })

export function uploadReport(id, file, kind) {
  const form = new FormData()
  form.append('file', file)
  form.append('kind', kind || '')
  return request(`/sessions/${id}/attachments`, { method: 'POST', body: form })
}

export const deleteReport = (id, attachmentId) =>
  request(`/sessions/${id}/attachments/${attachmentId}`, { method: 'DELETE' })

export const fileUrl = (encounterId, attachmentId) =>
  `/api/doctor/encounters/${encounterId}/attachments/${attachmentId}/file`

export const loginClinic = (email, password) =>
  request('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) })
export const getCurrentClinic = () => request('/auth/me')
export const logoutClinic = () => request('/auth/logout', { method: 'POST' })
export const getClinicQr = () => request('/clinic/qr')
export const rotateClinicQr = () => request('/clinic/qr/rotate', { method: 'POST' })
export const clinicQrImageUrl = () => '/api/clinic/qr.png'

export const getQueue = () => request('/doctor/queue')
export const getDoctorSession = (id) => request(`/doctor/encounters/${id}`)
export const getAnalysis = (id, attachmentId) =>
  request(`/sessions/${id}/attachments/${attachmentId}/analysis`)

/**
 * Open one streaming turn and hand each event to `on`.
 *
 * EventSource cannot POST, so this reads the response body itself. The parser
 * is small because the server only ever sends `event:`/`data:` pairs — but it
 * must buffer, since a chunk boundary can land in the middle of an event.
 *
 * Events: chunk {text} · upload_request {tests}
 *         done {finished, reason} · error {message}
 */
export async function streamTurn(path, { body, on, signal } = {}) {
  const response = await fetch(`/api${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
    credentials: 'same-origin',
    signal,
  })

  if (!response.ok) {
    let detail = `The assistant could not be reached (${response.status}).`
    try {
      const failure = await response.json()
      if (failure.detail) detail = failure.detail
    } catch {
      /* keep the generic message */
    }
    on({ event: 'error', data: { message: detail } })
    return
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let split
    while ((split = buffer.indexOf('\n\n')) !== -1) {
      const frame = buffer.slice(0, split)
      buffer = buffer.slice(split + 2)

      let name = 'message'
      let payload = ''
      for (const line of frame.split('\n')) {
        if (line.startsWith('event:')) name = line.slice(6).trim()
        else if (line.startsWith('data:')) payload += line.slice(5).trim()
      }
      if (!payload) continue
      try {
        on({ event: name, data: JSON.parse(payload) })
      } catch {
        /* a frame we cannot parse is not worth killing the stream over */
      }
    }
  }
}

/**
 * POST audio Blob to the STT endpoint and return the transcript string.
 * The audio is whatever the browser's MediaRecorder produces (WebM/Opus).
 */
export async function transcribeAudio(sessionId, audioBlob) {
  const csrf = document.cookie.split('; ').find((row) => row.startsWith('medbot_csrf='))?.split('=')[1]
  const form = new FormData()
  form.append('audio', audioBlob, 'recording.webm')
  const headers = {}
  if (csrf) headers['X-CSRF-Token'] = decodeURIComponent(csrf)
  const response = await fetch(`/api/sessions/${sessionId}/transcribe`, {
    method: 'POST',
    credentials: 'same-origin',
    headers,
    body: form,
  })
  if (!response.ok) {
    let detail = `Transcription failed (${response.status})`
    try { const b = await response.json(); if (b.detail) detail = b.detail } catch { /* ignore */ }
    throw new Error(detail)
  }
  const { text } = await response.json()
  return text || ''
}

/**
 * POST text to the TTS endpoint and return an ArrayBuffer of MP3 audio.
 * Hand the result directly to the Web Audio API for playback.
 */
export async function synthesizeText(sessionId, text, language = 'en') {
  const csrf = document.cookie.split('; ').find((row) => row.startsWith('medbot_csrf='))?.split('=')[1]
  const headers = { 'Content-Type': 'application/json' }
  if (csrf) headers['X-CSRF-Token'] = decodeURIComponent(csrf)
  const response = await fetch(`/api/sessions/${sessionId}/synthesize`, {
    method: 'POST',
    credentials: 'same-origin',
    headers,
    body: JSON.stringify({ text, language }),
  })
  if (!response.ok) {
    let detail = `Speech synthesis failed (${response.status})`
    try { const b = await response.json(); if (b.detail) detail = b.detail } catch { /* ignore */ }
    throw new Error(detail)
  }
  return response.arrayBuffer()
}
