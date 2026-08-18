// Everything that talks to the Python server lives here, so no component has
// to know a URL or how server-sent events are framed.

async function request(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    headers: options.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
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
    throw new Error(detail)
  }
  return response.status === 204 ? null : response.json()
}

export const getHealth = () => request('/health')
export const getLanguages = () => request('/languages')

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

export const fileUrl = (id, attachmentId) =>
  `/api/sessions/${id}/attachments/${attachmentId}/file`

export const getQueue = () => request('/doctor/sessions')
export const getDoctorSession = (id) => request(`/doctor/sessions/${id}`)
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
