# MedicalChatBOT — API Reference

> **Base URL (local dev):** `http://localhost:8000`  
> **Interactive docs:** `http://localhost:8000/docs` (Swagger UI)  
> **All request/response bodies are JSON** unless noted (file uploads use `multipart/form-data`).  
> **All timestamps** are ISO 8601 UTC strings, e.g. `"2026-08-21T15:30:00+00:00"`.

---

## Table of Contents

1. [Getting Started](#getting-started)
2. [Authentication](#authentication)
3. [Enumerations](#enumerations)
4. [Core Session API](#core-session-api-existing) — patient chat flow (disk-backed)
5. [Encounter API](#encounter-api-db-backed) — patient flow (PostgreSQL-backed)
6. [Doctor API](#doctor-api-db-backed) — doctor dashboard (PostgreSQL-backed)
7. [Attachment API](#attachment-api)
8. [Utility API](#utility-api)
9. [Server-Sent Events (SSE)](#server-sent-events-sse)
10. [Error Responses](#error-responses)
11. [cURL Examples](#curl-examples)
12. [JavaScript Examples](#javascript-examples)
13. [Python Examples](#python-examples)

---

## Getting Started

### 1. Start the backend server

```bash
# From the project root
uvicorn medbot.server:app --reload --port 8000
```

### 2. Check the server is healthy

```bash
curl http://localhost:8000/api/health
```

**Response:**
```json
{
  "ok": true,
  "key_configured": true,
  "analysis_available": false
}
```

### 3. Start the frontend (optional)

```bash
cd web && npm run dev
# Opens at http://localhost:5173
```

---

## Authentication

Clinic/doctor routes use a 12-hour database-backed login session. The opaque session
token is stored in an HttpOnly cookie; state-changing requests must also send the
readable `medbot_csrf` cookie in the `X-CSRF-Token` header. The React client does this
automatically. All doctor queries are scoped to the authenticated clinic.

Patient access starts from a clinic QR URL. Creating a session or encounter requires
the QR token and sets an HttpOnly, encounter-specific visit cookie. That cookie is
required for subsequent patient routes; knowing a session or encounter ID is not
sufficient. QR rotation blocks new check-ins through the old URL but does not interrupt
visits already in progress.

### `POST /api/auth/login`

```json
{ "email": "clinic@example.com", "password": "secret" }
```

Sets login and CSRF cookies and returns the account plus clinic name and slug. Invalid
credentials return `401`.

### Other authentication and QR endpoints

| Method and path | Purpose |
|---|---|
| `GET /api/auth/me` | Return the authenticated clinic account. |
| `POST /api/auth/logout` | Revoke the session; requires CSRF. |
| `GET /api/clinic/qr` | Return the current waiting-room URL. |
| `GET /api/clinic/qr.png` | Download the current QR as PNG. |
| `POST /api/clinic/qr/rotate` | Replace the QR token; requires CSRF. |
| `GET /api/public/clinics/{qr_token}` | Resolve safe clinic branding before check-in. |

Accounts are provisioned by an administrator rather than public signup:

```bash
python -m medbot.admin create-clinic --name "Riverside Clinic" --email clinic@example.com
```

The server requires `GEMINI_API_KEY`, `DATABASE_URL`, and a stable random
`AUTH_SECRET_KEY` of at least 32 characters.

---

## Enumerations

These string enums are used in request bodies and appear in responses.

### `EncounterStatus`

| Value | Meaning |
|---|---|
| `CREATED` | Encounter record created, patient hasn't started chat yet |
| `INTAKE_IN_PROGRESS` | Patient is actively talking to the AI |
| `READY_FOR_DOCTOR` | Interview complete, waiting for doctor |
| `WITH_DOCTOR` | Doctor is currently reviewing this patient |
| `COMPLETED` | Consultation finished |
| `SUMMARY_PENDING` | Report is being generated |
| `CANCELLED` | Patient left / cancelled |

### `MessageRole`

| Value | Meaning |
|---|---|
| `PATIENT` | Message typed by the patient |
| `ASSISTANT` | Message from the AI interviewer |
| `SYSTEM` | Internal system/stage direction (not shown to patient) |

### `RedFlagSeverity`

| Value | Meaning |
|---|---|
| `INFO` | Low-priority note |
| `MODERATE` | Warrants attention |
| `URGENT` | Needs immediate doctor review |

### `RedFlagSource`

| Value | Meaning |
|---|---|
| `SYSTEM` | Detected automatically |
| `LLM` | Flagged by the AI model |
| `DOCTOR` | Manually added by doctor |

### `RedFlagStatus`

| Value | Meaning |
|---|---|
| `OPEN` | Not yet reviewed |
| `ACKNOWLEDGED` | Doctor has seen it |
| `RESOLVED` | Addressed |

---

## Core Session API (Existing)

The original disk-backed patient flow. **Use this for the chat UI.** Check-in now
requires PostgreSQL so the visit can be assigned to a clinic and protected by a visit
cookie; transcript and attachment files continue to be mirrored on disk.

---

### `POST /api/sessions`

Create a new intake session and get back the session ID.

**Request Body:**
```json
{
  "clinic_token": "token-from-the-scanned-qr-url",
  "patient_name": "Asha Rao",
  "language": "en",
  "report_language": "en",
  "sex": "Female",
  "age": "34",
  "height": "162 cm",
  "weight": "58 kg"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `clinic_token` | `string` | Yes | Opaque token from `/#/c/{token}`. |
| `patient_name` | `string` | No | Patient's full name |
| `language` | `string` | No | BCP-47 language code or `"auto"`. Default: `"en"` |
| `report_language` | `string` | No | Language for doctor's report. Default: `"en"` |
| `sex` | `string` | No | `"Male"`, `"Female"`, or `"Other"` |
| `age` | `string` | No | Age in any format, e.g. `"34"`, `"34 years"` |
| `height` | `string` | No | e.g. `"162 cm"`, `"5'4"` |
| `weight` | `string` | No | e.g. `"58 kg"`, `"128 lbs"` |

**Response `200`:**
```json
{
  "id": "20260821-183009-asha-rao",
  "patient_name": "Asha Rao",
  "language": "en",
  "language_name": "English",
  "report_language": "en",
  "started_at": "2026-08-21T12:30:09+00:00"
}
```

---

### `POST /api/sessions/{session_id}/open`

Send the AI's opening greeting. **Must be called once before any messages.**  
Returns a [streaming SSE response](#server-sent-events-sse).

**Path Parameters:**

| Parameter | Type | Description |
|---|---|---|
| `session_id` | `string` | The `id` from `POST /api/sessions` |

**No request body.**

**Response:** SSE stream of `chunk`, `upload_request`, `done` events.

---

### `POST /api/sessions/{session_id}/messages`

Send one patient message and stream the AI's reply.

**Request Body:**
```json
{
  "text": "I have had a headache for two days."
}
```

| Field | Type | Constraints | Description |
|---|---|---|---|
| `text` | `string` | 1–4000 chars | What the patient typed |

**Response:** SSE stream of `chunk`, `upload_request`, `done`, `error` events.

---

### `POST /api/sessions/{session_id}/detect-language`

Auto-detect the patient's language from a sample of text, before the interview opens.

**Request Body:**
```json
{ "text": "मुझे सिरदर्द है" }
```

**Response `200`:**
```json
{
  "code": "hi",
  "native_name": "हिन्दी",
  "english_name": "Hindi"
}
```

---

### `POST /api/sessions/{session_id}/finish`

Generate the doctor's report and mark the session complete.  
Safe to call even if the interview was cut short.

**No request body.**

**Response `200`:**
```json
{
  "id": "20260821-183009-asha-rao",
  "report": {
    "patient_name": "Asha Rao",
    "age_and_sex": "34F",
    "one_line_summary": "34F, 2-day bilateral headache, no fever.",
    "symptoms": [...],
    "current_medications": [...],
    "allergies": "Not discussed",
    "family_history": "Not discussed",
    "lifestyle_and_social": "Not discussed",
    "patient_questions_for_doctor": "Not discussed",
    "information_gaps": "..."
  },
  "markdown": "## Patient Report\n...",
  "error": null,
  "attachments": []
}
```

---

### `GET /api/doctor/sessions`

*(Legacy — disk-based)* Get the doctor's waiting list, newest first.

**Response `200`:** Array of queue items:
```json
[
  {
    "id": "20260821-183009-asha-rao",
    "patient_name": "Asha Rao",
    "status": "complete",
    "started_at": "2026-08-21T12:30:09+00:00",
    "saved_at": "2026-08-21T12:45:00+00:00",
    "language": "en",
    "summary": "34F, 2-day bilateral headache.",
    "attachment_count": 1
  }
]
```

---

### `GET /api/doctor/sessions/{session_id}`

*(Legacy — disk-based)* Full session data including report markdown and transcript.

**Response `200`:**
```json
{
  "id": "20260821-183009-asha-rao",
  "status": "complete",
  "patient_name": "Asha Rao",
  "report": { "...": "..." },
  "markdown": "## Patient Report\n...",
  "transcript": "PATIENT: I have a headache...\nASSISTANT: ...",
  "attachments": [],
  "history_state": { "...": "..." },
  "analysis_available": false,
  "analysis_message": "..."
}
```

---

## Encounter API (DB-backed)

The new PostgreSQL-backed patient API. Parallel to the session API — both write the same data.

**Base prefix:** `/api/encounters`

---

### `POST /api/encounters`

Create a new encounter and a linked patient record in PostgreSQL.

**Request Body:**
```json
{
  "clinic_token": "token-from-the-scanned-qr-url",
  "patient_name": "Fatima Ali",
  "age": "38",
  "sex": "Female",
  "height": "160 cm",
  "weight": "65 kg",
  "language": "en",
  "report_language": "en",
  "chief_complaint": "Persistent cough"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `clinic_token` | `string` | Yes | Opaque token from `/#/c/{token}`. |
| `patient_name` | `string` | No | Full name |
| `age` | `string` | No | Free-text age |
| `sex` | `string` | No | `"Male"`, `"Female"`, `"Other"` |
| `height` | `string` | No | e.g. `"160 cm"` |
| `weight` | `string` | No | e.g. `"65 kg"` |
| `language` | `string` | No | Interview language code. Default: `"en"` |
| `report_language` | `string` | No | Report language code. Default: `"en"` |
| `chief_complaint` | `string` | No | Initial presenting complaint |

**Response `200`:**
```json
{
  "id": 42,
  "session_id": null,
  "patient_id": 17,
  "status": "INTAKE_IN_PROGRESS",
  "chief_complaint": "Persistent cough",
  "language": "en",
  "started_at": "2026-08-21T15:30:00+00:00",
  "completed_at": null,
  "created_at": "2026-08-21T15:30:00+00:00"
}
```

---

### `GET /api/encounters/{encounter_id}`

Get the current state of an encounter.

**Path Parameters:**

| Parameter | Type | Description |
|---|---|---|
| `encounter_id` | `integer` | The `id` from `POST /api/encounters` |

**Response `200`:** Same shape as `POST /api/encounters` response.

**Error `404`:** `{"detail": "Encounter not found."}`

---

### `POST /api/encounters/{encounter_id}/complaint`

Update or set the chief complaint for an encounter.

**Request Body:**
```json
{ "complaint": "Chest pain radiating to left arm" }
```

**Response `200`:** Updated `EncounterResponse`.

---

### `GET /api/encounters/{encounter_id}/messages`

Get the full message history for an encounter.

**Response `200`:**
```json
[
  {
    "id": 1,
    "encounter_id": 42,
    "role": "ASSISTANT",
    "content": "Hello! What brings you in today?",
    "sequence_number": 0,
    "created_at": "2026-08-21T15:30:01+00:00"
  },
  {
    "id": 2,
    "encounter_id": 42,
    "role": "PATIENT",
    "content": "I have a persistent cough for 2 weeks.",
    "sequence_number": 1,
    "created_at": "2026-08-21T15:30:15+00:00"
  }
]
```

---

### `POST /api/encounters/{encounter_id}/messages`

Persist a single message turn to the database.

**Request Body:**
```json
{
  "role": "PATIENT",
  "content": "I have been coughing for two weeks."
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `role` | `MessageRole` | Yes | Patient routes accept only `"PATIENT"`. |
| `content` | `string` | Yes | Message text (non-empty) |

**Response `200`:** `MessageResponse` object.

---

### `POST /api/encounters/{encounter_id}/answers`

Save a structured Q&A answer extracted from the conversation.

**Request Body:**
```json
{
  "topic": "hopi",
  "question": "When did the cough start?",
  "answer": "About two weeks ago",
  "message_id": 2
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `topic` | `string` | Yes | History category: `"hopi"`, `"pmhx"`, `"medications"`, etc. |
| `question` | `string` | Yes | The question that was asked |
| `answer` | `string` | Yes | What the patient said |
| `message_id` | `integer` | No | The `EncounterMessage.id` this answer came from |

**Response `200`:**
```json
{
  "id": 5,
  "encounter_id": 42,
  "topic": "hopi",
  "question": "When did the cough start?",
  "answer": "About two weeks ago",
  "created_at": "2026-08-21T15:31:00+00:00"
}
```

---

### `POST /api/encounters/{encounter_id}/complete`

Mark an encounter as `READY_FOR_DOCTOR`. Sets `completed_at` timestamp.

**No request body.**

**Response `200`:** Updated `EncounterResponse` with `status: "READY_FOR_DOCTOR"`.

---

## Doctor API (DB-backed)

PostgreSQL-backed doctor dashboard API.

**Base prefix:** `/api/doctor`

---

### `GET /api/doctor/queue`

Get this clinic's patient waiting list in arrival order. Excludes `CANCELLED` encounters.

**No parameters.**

**Response `200`:**
```json
[
  {
    "encounter_id": 42,
    "session_id": "20260821-153000-fatima-ali",
    "patient_name": "Fatima Ali",
    "age": "38",
    "sex": "Female",
    "chief_complaint": "Persistent cough",
    "status": "READY_FOR_DOCTOR",
    "language": "en",
    "started_at": "2026-08-21T15:30:00+00:00",
    "completed_at": "2026-08-21T15:45:00+00:00",
    "has_urgent_red_flag": false,
    "attachment_count": 1
  }
]
```

| Field | Description |
|---|---|
| `encounter_id` | DB primary key — use this for all subsequent doctor API calls |
| `session_id` | Disk session folder name (can be null for DB-only encounters) |
| `has_urgent_red_flag` | `true` if any red flag has severity `URGENT` |
| `attachment_count` | Number of reports the patient uploaded |

---

### `GET /api/doctor/encounters/{encounter_id}`

Get the full encounter overview for the doctor's chart view.

**Response `200`:**
```json
{
  "encounter_id": 42,
  "session_id": "20260821-153000-fatima-ali",
  "status": "READY_FOR_DOCTOR",
  "language": "en",
  "started_at": "2026-08-21T15:30:00+00:00",
  "completed_at": "2026-08-21T15:45:00+00:00",
  "patient": {
    "id": 17,
    "name": "Fatima Ali",
    "age": "38",
    "sex": "Female",
    "height": "160 cm",
    "weight": "65 kg",
    "created_at": "2026-08-21T15:30:00+00:00"
  },
  "chief_complaint": "Persistent cough",
  "history_state": {
    "demographics": { "...": "..." },
    "presenting_complaints": [ "..." ],
    "hopi": { "...": "..." }
  },
  "report_data": {
    "patient_name": "Fatima Ali",
    "one_line_summary": "38F, 2-week cough with evening fever.",
    "symptoms": [ "..." ],
    "current_medications": [],
    "allergies": "Not discussed"
  },
  "report_markdown": "## Patient Report\n...",
  "soap_report": null,
  "clinical_brief": {
    "chief_complaint": "Persistent cough",
    "attention_items": [],
    "facts": [],
    "timeline": [],
    "open_questions": [],
    "medications": [],
    "allergies": []
  },
  "transcript": [],
  "red_flags": [],
  "attachments": [
    {
      "id": 3,
      "encounter_id": 42,
      "attachment_key": "att-abc123",
      "filename": "chest-xray.pdf",
      "content_type": "application/pdf",
      "size_bytes": 204800,
      "kind": "X-ray",
      "created_at": "2026-08-21T15:40:00+00:00"
    }
  ],
  "message_count": 14
}
```

---

### `GET /api/doctor/encounters/{encounter_id}/messages`

Get the complete conversation transcript for an encounter.

**Response `200`:** Array of `MessageResponse` objects (same shape as patient messages endpoint).

---

### `GET /api/doctor/encounters/{encounter_id}/history`

Get the latest structured history state snapshot.

**Response `200`:**
```json
{
  "id": 8,
  "encounter_id": 42,
  "version": 3,
  "data": {
    "demographics": { "name": { "value": "Fatima Ali", "status": "PATIENT_REPORTED" } },
    "presenting_complaints": [
      { "complaint": "cough", "duration": "2 weeks", "status": "PATIENT_REPORTED" }
    ],
    "hopi": {
      "onset": { "value": "2 weeks ago", "status": "PATIENT_REPORTED" },
      "character": { "value": "dry, non-productive", "status": "PATIENT_REPORTED" }
    }
  },
  "updated_at": "2026-08-21T15:44:00+00:00"
}
```

Returns `null` if no history has been extracted yet.

---

### `GET /api/doctor/encounters/{encounter_id}/attachments`

Get all attachments for an encounter.

**Response `200`:** Array of `AttachmentResponse` objects.

---

### `GET /api/doctor/encounters/{encounter_id}/attachments/{attachment_id}/file`

Serve an attachment only after verifying that both encounter and attachment belong to
the authenticated clinic.

---

### `PATCH /api/doctor/encounters/{encounter_id}/status`

Update the encounter status (e.g. when doctor opens a chart, or marks complete).

**Request Body:**
```json
{ "status": "WITH_DOCTOR" }
```

**Response `200`:**
```json
{
  "encounter_id": 42,
  "status": "WITH_DOCTOR"
}
```

**Valid status transitions for doctor actions:**

| Current Status | Valid Next Statuses |
|---|---|
| `READY_FOR_DOCTOR` | `WITH_DOCTOR`, `COMPLETED`, `CANCELLED` |
| `WITH_DOCTOR` | `COMPLETED`, `CANCELLED` |
| `COMPLETED` | *(terminal)* |

---

## Attachment API

File uploads live on disk, while ownership metadata is mirrored to PostgreSQL. Patient
file routes require the visit cookie; clinicians use the scoped doctor file endpoint.

---

### `POST /api/sessions/{session_id}/attachments`

Upload a test report or scan.

**Content-Type:** `multipart/form-data`

| Field | Type | Description |
|---|---|---|
| `file` | binary | The report file (PDF, image, etc.) |
| `kind` | string | Optional label: `"Blood test"`, `"X-ray"`, `"MRI"`, etc. |

**Response `200`:**
```json
{
  "id": "att-abc123",
  "filename": "blood-test.pdf",
  "content_type": "application/pdf",
  "kind": "Blood test",
  "analysis": null,
  "analysis_status": "not_implemented"
}
```

---

### `POST /api/sessions/{session_id}/attachments/acknowledge`

Tell the AI that files have just been uploaded so it can respond and move on.

**No request body.**

**Response:** SSE stream (AI acknowledges the upload).

---

### `DELETE /api/sessions/{session_id}/attachments/{attachment_id}`

Remove an uploaded file.

**Response `200`:**
```json
{ "removed": "att-abc123" }
```

---

### `GET /api/sessions/{session_id}/attachments/{attachment_id}/file`

Serve the actual file (for display in the doctor's chart). Returns the file inline.

**Response:** Binary file with appropriate `Content-Type`. 

**Headers:**
```
Content-Disposition: inline; filename="blood-test.pdf"
```

---

## Utility API

---

### `GET /api/health`

Server health check.

**Response `200`:**
```json
{
  "ok": true,
  "key_configured": true,
  "analysis_available": false
}
```

---

### `GET /api/languages`

List all supported interview languages.

**Response `200`:**
```json
[
  { "code": "en", "english_name": "English", "native_name": "English", "greeting": "Hello" },
  { "code": "hi", "english_name": "Hindi", "native_name": "हिन्दी", "greeting": "नमस्ते" },
  { "code": "mr", "english_name": "Marathi", "native_name": "मराठी", "greeting": "नमस्कार" }
]
```

---

## Server-Sent Events (SSE)

The streaming endpoints (`/open`, `/messages`, `/attachments/acknowledge`) return SSE rather than JSON. Each frame is:

```
event: <event_name>
data: <json_payload>

```

### Event Types

#### `chunk`
A piece of the AI's reply arriving in real time.
```json
{ "text": "I see — and how long has that been going on?" }
```

#### `upload_request`
The AI wants the patient to upload a test report. Open the upload panel.
```json
{ "tests": "CBC and chest X-ray" }
```

#### `done`
The stream has finished.
```json
{
  "finished": false,
  "reason": null,
  "patient_turns": 3
}
```
When `finished: true`, call `POST /api/sessions/{id}/finish` to generate the report.

#### `error`
Something went wrong on the server side.
```json
{ "message": "The Gemini API is rate-limiting this key. Wait a moment and try again." }
```

### Reading SSE in JavaScript

```javascript
import { streamTurn } from './api.js'   // already implemented in web/src/api.js

await streamTurn(`/sessions/${sessionId}/messages`, {
  body: { text: "I have a headache" },
  on: ({ event, data }) => {
    if (event === 'chunk')          appendText(data.text)
    if (event === 'upload_request') openUploadPanel(data.tests)
    if (event === 'done' && data.finished) callFinish()
    if (event === 'error')          showError(data.message)
  }
})
```

---

## Error Responses

All errors follow FastAPI's standard format:

```json
{ "detail": "Human-readable error message here." }
```

| Status | Meaning |
|---|---|
| `400` | Bad request — invalid input |
| `404` | Session or encounter not found |
| `409` | Conflict — e.g. sending to an already-finished session |
| `500` | Internal server error |
| `503` | Server misconfigured — missing API key |

---

## cURL Examples

### Full patient flow

```bash
# 1. Create a session
SESSION=$(curl -s -X POST http://localhost:8000/api/sessions \
  -c patient.cookies \
  -H "Content-Type: application/json" \
  -d '{"clinic_token":"'$QR_TOKEN'","patient_name":"Asha","sex":"Female","age":"34"}' | jq -r .id)

echo "Session ID: $SESSION"

# 2. Open (get AI greeting) — SSE stream
curl -s -N -b patient.cookies -X POST http://localhost:8000/api/sessions/$SESSION/open

# 3. Send a message — SSE stream
curl -s -N -b patient.cookies -X POST http://localhost:8000/api/sessions/$SESSION/messages \
  -H "Content-Type: application/json" \
  -d '{"text":"I have had a headache for two days."}'

# 4. Finish and get the report
curl -s -b patient.cookies -X POST http://localhost:8000/api/sessions/$SESSION/finish | jq .report.one_line_summary
```

### Upload a report

```bash
curl -b patient.cookies -X POST http://localhost:8000/api/sessions/$SESSION/attachments \
  -F "file=@/path/to/blood-test.pdf" \
  -F "kind=Blood test"
```

### Doctor queue

```bash
# Log in once and retain the HttpOnly session cookie
curl -s -c doctor.cookies -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"clinic@example.com","password":"your-password"}'

# DB-backed, scoped to the logged-in clinic
curl -b doctor.cookies http://localhost:8000/api/doctor/queue | jq '.[].patient_name'

# Get full chart for encounter 42
curl -b doctor.cookies http://localhost:8000/api/doctor/encounters/42 | jq .chief_complaint
```

---

## JavaScript Examples

### Create an encounter (DB-backed)

```javascript
const encounter = await fetch('/api/encounters', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  credentials: 'same-origin',
  body: JSON.stringify({
    clinic_token: qrToken,
    patient_name: 'Asha Rao',
    age: '34',
    sex: 'Female',
    height: '162 cm',
    weight: '58 kg',
    language: 'en',
    chief_complaint: 'Persistent headache'
  })
}).then(r => r.json())

console.log(encounter.id)        // 42
console.log(encounter.status)    // "INTAKE_IN_PROGRESS"
```

### Get doctor queue (DB-backed)

```javascript
const queue = await fetch('/api/doctor/queue', { credentials: 'same-origin' }).then(r => r.json())
queue.forEach(item => {
  console.log(`${item.patient_name} — ${item.chief_complaint} — ${item.status}`)
  if (item.has_urgent_red_flag) console.warn('🚨 URGENT RED FLAG')
})
```

### Get full encounter for doctor dashboard

```javascript
const chart = await fetch(`/api/doctor/encounters/${encounterId}`, { credentials: 'same-origin' }).then(r => r.json())

console.log(chart.patient.name)
console.log(chart.chief_complaint)
console.log(chart.report_data?.one_line_summary)
console.log(chart.report_markdown)   // ready-to-render markdown
console.log(chart.red_flags)         // array of red flag objects
console.log(chart.message_count)     // how many turns were in the interview
```

---

## Python Examples

### Using `httpx` (for scripts / tests)

```python
import httpx

BASE = "http://localhost:8000/api"

# Create session; Client retains the patient visit cookie
patient = httpx.Client()
r = patient.post(f"{BASE}/sessions", json={
    "clinic_token": qr_token,
    "patient_name": "Raj Kumar",
    "age": "45",
    "sex": "Male",
    "language": "en",
})
session_id = r.json()["id"]

# Stream the opening greeting
with patient.stream("POST", f"{BASE}/sessions/{session_id}/open") as resp:
    for line in resp.iter_lines():
        if line.startswith("data:"):
            import json
            event = json.loads(line[5:])
            # process event...

# Log in and get this clinic's queue
doctor = httpx.Client()
doctor.post(f"{BASE}/auth/login", json={"email": email, "password": password}).raise_for_status()
queue = doctor.get(f"{BASE}/doctor/queue").json()
print(f"{len(queue)} patients in queue")

# Get full encounter
chart = doctor.get(f"{BASE}/doctor/encounters/{queue[0]['encounter_id']}").json()
print(chart["report_data"]["one_line_summary"])
```

### Using `requests`

```python
import requests, json

BASE = "http://localhost:8000/api"

# Create and complete an encounter; Session retains the patient visit cookie
patient = requests.Session()
enc = patient.post(f"{BASE}/encounters", json={
    "clinic_token": qr_token,
    "patient_name": "Test Patient",
    "age": "30",
    "sex": "Male",
    "chief_complaint": "Chest pain",
}).json()

encounter_id = enc["id"]

# Add a message
patient.post(f"{BASE}/encounters/{encounter_id}/messages", json={
    "role": "PATIENT",
    "content": "I have chest pain since yesterday."
})

# Mark complete
patient.post(f"{BASE}/encounters/{encounter_id}/complete")

# Doctor queue
doctor = requests.Session()
doctor.post(f"{BASE}/auth/login", json={"email": email, "password": password}).raise_for_status()
queue = doctor.get(f"{BASE}/doctor/queue").json()
print(json.dumps(queue[0], indent=2, default=str))
```

---

## Interactive Documentation

FastAPI auto-generates interactive docs at:

| URL | Description |
|---|---|
| `http://localhost:8000/docs` | Swagger UI — try all endpoints in the browser |
| `http://localhost:8000/redoc` | ReDoc — clean read-only reference |
| `http://localhost:8000/openapi.json` | Raw OpenAPI 3.1 JSON schema |

> **Tip:** Use the Swagger UI to test endpoints without writing any code. Click an endpoint → "Try it out" → fill in the body → "Execute".
