# MedicalChatBOT

MedicalChatBOT is a multilingual pre-visit intake application built with FastAPI,
React, PostgreSQL, and pgvector. It gives patients a conversational check-in and gives
clinicians a structured history, red-flag observations, attachments, transcript, and
concise SOAP handoff.

The system is documentation support, not a clinician. It does not diagnose, prescribe,
recommend treatment, or interpret uploaded reports. Red flags are patient-reported
observations for clinical attention, not diagnoses or automated triage decisions.

See [architecture.md](architecture.md) for component boundaries and data flow, and
[API.md](API.md) for endpoint details.

## Current capabilities

- Multilingual streaming patient interview over server-sent events.
- Existing terminal and React patient/doctor flows remain supported.
- Versioned guideline PDF ingestion as an offline/admin operation.
- Complaint embedding and top-k guideline retrieval from PostgreSQL/pgvector.
- One strict, guideline-grounded `QuestionPlan` when the chief complaint is received.
- Saved-plan interview questions instead of hardcoded complaint-specific branches.
- Strict periodic extraction every three patient answers into `HistoryState` JSONB.
- Persistence of INFO, MODERATE, and URGENT red-flag observations.
- Retrieval and small plan extension when extraction requests additional topics.
- One strict SOAP summary when intake completes, with safe pending/retry behavior.
- Doctor view ordered for rapid review, with the raw transcript collapsed by default.
- Clinic-scoped QR admission and email/password clinic login.
- Deterministic 30-second doctor brief and patient-reported timeline, with SOAP secondary.
- Test-report upload and clinician viewing without automated interpretation.

## Safety boundaries

The LLM services are deliberately separated and constrained:

- Question planning may use only retrieved guideline excerpts.
- Periodic extraction records only supported patient information and observations.
- SOAP generation distinguishes patient reports from objective information.
- Objective remains empty or minimal when no examination data exists.
- No service may diagnose, suggest a differential, prescribe, recommend treatment, or
  invent guideline content or examination findings.
- If periodic extraction fails, the deterministic interview continues.
- If SOAP generation fails, the encounter becomes `SUMMARY_PENDING` and all accumulated
  history remains available.

## Requirements

- Python 3.11+
- Node.js 18+
- PostgreSQL with the `vector` extension available
- A Gemini API key with access to the configured chat and embedding models

## Setup

Create the Python environment and configuration:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set at least these values in `.env`:

```dotenv
GEMINI_API_KEY="your-key"
DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/medicalchatbot"
AUTH_SECRET_KEY="generate-at-least-32-random-characters"
PUBLIC_APP_URL="http://localhost:5173"
```

Create the database, ensure PostgreSQL can enable `vector`, and apply every migration:

```bash
alembic upgrade head
```

The migration chain is cumulative and should not be pruned:

- `001_initial_schema.py`
- `002_add_pgvector.py`
- `003_guideline_question_planning.py`
- `004_periodic_extraction_state.py`
- `005_clinic_tenancy_auth.py`

Create the first clinic after migrating. The password is prompted securely:

```bash
python -m medbot.admin create-clinic \
  --name "Riverside Family Practice" \
  --email "clinic@example.com" \
  --adopt-unassigned
```

The command prints the permanent waiting-room URL. Log in at `#/doctor` to download its
QR image or rotate it. Rotation immediately invalidates the previously printed code.

Install frontend packages:

```bash
cd web
npm install
cd ..
```

## Run locally

Start the API and React development server in separate terminals:

```bash
uvicorn medbot.server:app --reload --port 8000
```

```bash
cd web
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to FastAPI on port 8000.
Interactive API documentation is available at `http://localhost:8000/docs`.

The terminal client remains available:

```bash
python -m medbot
python -m medbot --lang hi
python -m medbot --lang auto
python -m medbot --name "Asha Rao"
python -m medbot --lang ta --report-lang en
```

Run `python -m medbot --list-models` if a configured model is unavailable for the API
key. Model identifiers and call intervals are defined in `medbot/config.py`.

## Ingest a guideline PDF

Guidelines belong under `guidelines/` in a versioned layout, for example:

```text
guidelines/
└── nice-chest-pain/
    └── 2026-01.pdf
```

Ingestion is an offline/admin command. Patient requests never parse or embed PDFs.

```bash
python -m medbot.services.ingest_cli \
  --version 2026-01 \
  --title "NICE chest pain guideline" \
  guidelines/nice-chest-pain/2026-01.pdf
```

Useful administration commands:

```bash
# Replace the stored chunks for the same source file and version
python -m medbot.services.ingest_cli --version 2026-01 --force guidelines/example.pdf

# List ingested sources
python -m medbot.services.ingest_cli --list

# Verify retrieval
python -m medbot.services.ingest_cli --query "persistent chest pain" --top-k 5
```

The ingestion pipeline extracts text page by page, creates overlapping chunks, embeds
them with the configured Gemini embedding model, and stores content, vector, document
version, page, section, checksum, and metadata in PostgreSQL.

## Patient flow

1. The patient scans the clinic's permanent QR code and opens `/#/c/{token}`.
2. The server resolves the token and shows only that clinic's branded check-in.
3. Starting check-in creates a new clinic-scoped patient row and encounter plus an
   HttpOnly visit cookie. Repeat visits are not automatically linked.
4. Record the patient's chief complaint.
5. Embed the complaint, retrieve guideline chunks, and persist one validated plan.
6. Ask questions from that saved plan; do not re-plan each message.
7. Every three patient answers, analyse the latest Q&A batch and merge supported fields
   into the current `HistoryState`.
8. Persist any clinical-attention observations in `red_flags`.
9. If additional topics are requested, retrieve fresh chunks and append a small,
   deduplicated branch to the current plan.
10. When the branch is exhausted with no additional topics, mark the encounter ready for
   summary.
11. At completion, generate and save one SOAP report. A failed call leaves the encounter
    pending and safe to retry.

The original `/api/sessions/*` flow remains the browser chat path and mirrors structured
encounter data to PostgreSQL where available. The `/api/encounters/*` routes expose the
database-native workflow directly.

## Doctor flow

The clinic logs in at `/#/doctor`. Every query is filtered by the authenticated
`clinic_id`; cross-clinic encounters return `404`. The waiting list remains in arrival
order and visually marks attention observations without treating them as automated
triage. The encounter view prioritises:

1. Chief complaint
2. Red flags and reported allergies
3. Deterministic 30-second brief
4. Patient-reported timeline and open questions
5. Medications, past history, and family/social history
6. Attachments
7. SOAP documentation, collapsed by default
8. Raw transcript, collapsed by default

Important endpoints include:

```http
POST /api/encounters/{id}/generate-summary
GET  /api/doctor/encounters/{id}/summary
GET  /api/doctor/encounters/{id}
GET  /api/doctor/queue
```

The legacy disk-backed doctor routes remain for compatibility but now require clinic
authentication and ownership of the corresponding encounter.

## Persistence

### PostgreSQL

Structured data is stored in:

- encounters, ordered messages, and explicit answers;
- clinic accounts, hashed login sessions, encrypted QR admission tokens, and visit-token hashes;
- current and versioned `HistoryState` JSONB;
- red flags and review state;
- one SOAP report per encounter;
- guideline documents, chunks, vectors, and provenance;
- one question plan per encounter, including retrieved chunk IDs.

### Session files

The existing flow also writes `sessions/<session-id>/`:

| Path | Contents |
|---|---|
| `doctor-report.md` | Clinician-readable structured history report. |
| `transcript.txt` | Raw patient/assistant conversation. |
| `session.json` | Machine-readable session and history data. |
| `attachments/` | Uploaded files in their original form. |

Live streaming interviews are held in server memory while active and saved to disk as
they progress. PostgreSQL stores the structured encounter state. A production,
multi-process deployment still needs shared live-session storage such as Redis.

## Project layout

```text
medbot/
├── server.py                 FastAPI app, legacy session API, SSE integration
├── interview.py              streaming interview and saved-plan consumption
├── history_schema.py         structured patient-history models
├── history_manager.py        deterministic next-topic guidance
├── report.py                 HistoryState to clinician Markdown
├── db/
│   ├── models.py             SQLAlchemy models
│   ├── repositories.py       persistence operations
│   └── routes/               patient and doctor encounter APIs
└── services/
    ├── ingestor.py           page-aware PDF extraction and chunking
    ├── ingest_cli.py         offline guideline administration
    ├── embedder.py           Gemini embedding adapter
    ├── vector_store.py       pgvector persistence and search
    ├── rag_service.py        ingestion/retrieval orchestration
    ├── question_planner.py   strict initial and additional planning
    ├── periodic_extraction.py strict batched history/red-flag extraction
    └── soap_generator.py     strict final SOAP generation

alembic/                      database migrations
guidelines/                   versioned source PDFs
tests/                        ingestion, retrieval, extraction, SOAP, DB integration
web/src/                      React patient and clinician application
```

## LLM request cadence

| Operation | Cadence |
|---|---|
| Interview response | Once per conversational turn. |
| Initial question planning | Once when the chief complaint is first set. |
| Periodic extraction | Once per three patient answers by default. |
| Additional question planning | Only when extraction returns additional topics. |
| SOAP generation | Once at completion; retried only after pending/failure. |
| Guideline document embeddings | Offline during ingestion. |
| Complaint/query embedding | Once per retrieval operation. |

This separation is intentional: structured extraction and summary calls are not made on
every patient message.

## Tests

Run backend tests:

```bash
python -m pytest -q
```

Build the frontend:

```bash
cd web
npm run build
```

Database tests require a reachable PostgreSQL database configured by `DATABASE_URL`.

## Production readiness

This repository is currently suitable for local development and controlled evaluation.
Clinic authentication and tenant filtering are implemented. Before clinical deployment,
add encryption at rest and in transit, retention and consent controls, audit logging,
multi-process live-session storage, monitoring, and a defined human response workflow
for urgent observations. A clinical safety, privacy, and regulatory review is required.

Uploaded report analysis remains intentionally unimplemented. Attachments are stored and
shown to clinicians, but their content is not interpreted by the application.
