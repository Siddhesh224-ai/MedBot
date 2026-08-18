# MedicalChatBOT

**The clinic's first point of contact with a patient.** Before the appointment, the
patient explains what is wrong to the chatbot — in plain, everyday language, in whatever
language they speak. The doctor then walks into the room already holding the patient's
details and their complaint, written up as a one-page summary they can read in under a
minute.

The patient gets a conversation, not a form. The doctor gets structure, not a wall of
chat log.

There are two front ends over the same engine: a terminal one for development, and a
React check-in the patient uses in the waiting room — which also lets them attach the
test reports they already have.

## Why this exists

The first several minutes of an appointment go to retrieval: what is wrong, since when,
what have you tried, are you allergic to anything. None of it needs a doctor; all of it
costs the doctor's time. The usual fix — a paper form at reception — cannot follow up on
an answer, is written in clinical language, is in one language, and is too dense to be
read under time pressure.

A conversation fixes all four. It follows up where the value is, it asks in words the
patient uses, it runs in the patient's language while the report arrives in the doctor's,
and it hands over something scannable rather than something filed.

It is a recording and translation layer, not a clinical one: it moves what the patient
knows to where the doctor can read it, and stops. It does not diagnose, does not triage,
and does not interpret uploaded lab reports — each of those left out on purpose.

**The full reasoning, including the case for each of those omissions, is in
[WHY.md](WHY.md).**

## What it does

1. **Interviews the patient** — one short question at a time, in their own language, in
   words a person with no medical training uses. It follows what the patient says
   rather than marching down a questionnaire.
2. **Covers what a doctor needs** — for each symptom: where, when it started, how it has
   changed, constant or intermittent, severity, what makes it worse and better, what
   comes with it. Plus timeline, what they already tried, history, medications,
   allergies, family history, relevant lifestyle, and what the patient wants to ask.
3. **Asks about tests already done** — most patients will not think to mention the
   blood work or scan they had last week. It asks, and if they have the report it opens
   an upload panel so the doctor can see the document itself before the appointment.
4. **Reads the story back** before finishing, so the patient can correct it.
5. **Writes the doctor's report** — a structured, scannable Markdown summary saved
   alongside the full transcript.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # already present in this project
pip install -r requirements.txt
cp .env.example .env      # then put your GEMINI_API_KEY in it
```

## Use

### The web check-in

Two processes: the API and the frontend.

```bash
uvicorn medbot.server:app --reload --port 8000    # terminal 1
cd web && npm install && npm run dev              # terminal 2
```

Then open **http://localhost:5173**.

- **Patient check-in** — name, language, then the conversation. Test reports can be
  attached at any point from the panel on the right; when the patient mentions a test
  they have had, the assistant opens that panel itself and asks for it.
- **Clinician view** — the waiting list, and one patient's summary: symptoms, the
  tests they mentioned, and the attached documents, which open in a viewer. There is
  a link between the two views in the header.

Vite proxies `/api` to the Python server, so there is no URL to configure. For a single
process, `npm run build` in `web/` and serve `web/dist` in front of the API.

### The terminal

```bash
python -m medbot                      # pick a language from a menu, then talk
python -m medbot --lang hi            # start straight in Hindi
python -m medbot --lang auto          # work out the language from the first thing typed
python -m medbot --name "Asha Rao"
python -m medbot --lang ta --report-lang en    # patient in Tamil, report in English
```

Type `quit` at any point to stop early — the report is still written from whatever was
covered, with the unanswered parts listed under **Not established in the interview**.

## Multi-lingual

The patient's language and the doctor's language are separate settings, which is the
point: a patient can be interviewed in Marathi while the clinic gets its report in
English. Direct quotes of the patient stay in the original language with a translation
in brackets, so nothing is lost in paraphrase.

18 languages ship in `medbot/languages.py`. Adding one is a single line in the
`LANGUAGES` dict — the prompts, the CLI menu and the detector all read from it. There
is no separate translation layer to maintain, because the model is instructed to speak
the language rather than being handed pre-translated strings.

Language can be set with `--lang`, chosen from the startup menu, or detected from the
patient's first message with `--lang auto`. If the patient switches language mid-
conversation, the assistant follows them.

## Output

Each session writes a folder under `sessions/`:

| File | What it is |
|---|---|
| `doctor-report.md` | The summary for the doctor |
| `transcript.txt` | The full conversation |
| `session.json` | Structured record — the report as data |
| `attachments/` | Test reports the patient uploaded, as they sent them |

The report opens with a one-line summary, so the important part is visible without
scrolling. `session.json` is the machine-readable
form if you want to push this into an EHR later.

## Test reports

A patient who has had blood work or a scan is carrying the most useful thing the doctor
could have before the appointment, and will usually not volunteer it. So the interviewer
asks every patient once, and has a tool — `request_test_upload` — that opens the upload
panel in the browser at the moment they say yes. Whatever they say the result was is
recorded either way, in their own words, because a patient without the report still has
the story.

The files are stored inside the session folder next to the transcript, so one folder is
still the whole visit and deleting it deletes everything. Nothing is interpreted: the
assistant is told explicitly that it cannot see inside an attachment and must not
pretend otherwise, and the doctor opens the original document themselves.

PDFs, photos, and text, up to 20 MB each — see `medbot/attachments.py`.

## Layout

```
medbot/
  cli.py          terminal front end
  server.py       HTTP + SSE front end for the React app
  interview.py    the conversation engine — streaming, tools, transcript
  prompts.py      the system prompts for interviewing and for reporting
  schema.py       the shape of the doctor's report
  report.py       transcript -> structured report -> Markdown
  languages.py    the language registry and detection
  attachments.py  uploaded test reports: validation and storage
  analysis.py     reading those reports — future scope, see below
  storage.py      writing sessions to disk
  config.py       models, thinking levels, limits

web/
  src/pages/      CheckIn · Consult · Finished · Doctor · Chart
  src/components/ UploadRail · AttachmentViewer · ReportAnalysis
  src/api.js      every call to the server, including the SSE reader
```

The interview streams to the browser over server-sent events. The same stream carries
the things that are not text — the upload panel should open —
which is what the CLI printed as banners.

State lives in two places: interviews in progress are in the server's memory, and every
visit is on disk from the moment it starts. A restart loses only conversations that are
mid-flight, and the clinician view reads from disk only. A real deployment would move
the live ones into Redis and put the whole thing behind authentication.

Built on Google's `google-genai` SDK. The interview runs a fast model at low thinking
for natural replies; the report runs at high thinking because it is written once and
read by a clinician. Model IDs live in `medbot/config.py`.

Two functions are available to the interviewer: `request_test_upload`, which opens the
upload panel, and `complete_intake`, which ends the conversation once the patient has
confirmed the summary. The function-calling loop is driven manually (Gemini's automatic
function calling is disabled) so that a tool whose only job is a side effect costs no
extra API request — see **Request budget** below.

### Request budget

Free-tier Gemini quota is per model and small, so the interview and the report run on
**different models on purpose** — not for quality reasons but so they draw on separate
buckets. A visit costs roughly:

| | requests |
|---|---|
| greeting | 1 |
| one per patient message | ~15 |
| tool turns | 0 extra, when the model speaks in the same turn |
| doctor's report | 1 |

That is ~16 on `INTERVIEW_MODEL` and **1** on `REPORT_MODEL`. Putting both on one model
means a normal visit exhausts that model's allowance and the report — the deliverable —
is the request that gets refused.

One call per patient message is the floor for a chatbot. If you need to go lower, the
lever is the prompt: have the interviewer ask two or three related questions per message
instead of one, which roughly halves the turn count. It costs patient experience, which
is why it is not the default.

A 429 means quota, not breakage, and Google's error names the metric and a retry delay.
Note that rejected requests also count against the window, so retrying hard makes it
worse — wait for the stated delay.

### Check your model IDs first

```bash
python -m medbot --list-models
```

Model availability varies by API key and tier. The defaults in `config.py` are taken
from the SDK's own model table, not from a live check against your account — if you get
a 404 on the first message, run the command above and update the three constants.

## Limits, deliberately

Every one of these is a decision, not a gap. The reasoning behind each is in
[WHY.md](WHY.md#what-it-deliberately-does-not-do).

- **It is not a doctor.** It does not diagnose, does not name likely conditions, and
  does not give or change treatment advice. The report contains no diagnosis — only
  what the patient said, organised.
- **It does not triage.** It records what the patient said and does not judge how
  urgent or serious it is. Nothing in the intake or the report flags a case as needing
  attention sooner — deciding who is seen first is entirely the clinic's job, exactly
  as it was before this software existed.
- **It is not an emergency service.** A patient in trouble needs a person, not a form.
  The check-in says so on screen and gives the practice number.
- **Nothing is verified.** Everything in the report is the patient's own account.
- **Sessions contain health information.** They are written to local disk only and
  `sessions/` is gitignored. If you deploy this, that folder is the thing to think
  hardest about — encryption, retention, and who can read it. Uploaded reports raise
  the stakes: they carry the patient's name, the lab's name and their actual results.
- **The clinician view has no authentication.** It is one URL away from the patient's,
  which is right for a demo on one laptop and wrong for anything else. Put a login in
  front of `/api/doctor/*` before this goes near a network.
- **Nothing reads the attachments.** They are stored and shown, not analysed. An empty
  analysis panel must never be mistaken for "nothing abnormal found".

## Future scope: reading the uploaded reports

Automated analysis of an attached lab report is **designed but not implemented**. The
seam is in place — the API returns an analysis for every attachment and the clinician
view has a slot for it; both handle today's honest answer, `not_implemented`. Filling in
`analyse()` in `medbot/analysis.py` is the whole job.

It is deliberately not done yet, because the hard parts are not the code:

- **It must not diagnose.** The rest of this project never interprets; it records what
  the patient said. "Likely anaemia" changes what the software is. The honest version
  extracts the values, marks the ones the report itself flags as out of range, and stops.
- **Reference ranges belong to the lab.** They vary by lab, method, age and sex, and they
  are printed on the page. Read them off it; never apply a built-in table.
- **A wrong number is worse than no number.** OCR of a photographed lab sheet misreads
  decimal points. Every value needs the page it came from shown beside it, and anything
  uncertain should be dropped rather than guessed.

`medbot/analysis.py` carries the data shapes and the sketch of the Gemini call — Gemini
takes PDFs and images directly, so the mechanics are short. Set `AVAILABLE = True` in
that file and the frontend switches from the placeholder to the real panel.

## Extending

- **New language** — one line in `LANGUAGES`.
- **Different questions** — edit `INTAKE_CHECKLIST` in `prompts.py`.
- **Different report shape** — edit `DoctorReport` in `schema.py`; the extraction step
  follows the model automatically, then update `render_markdown`.
- **Different front end** — `Interview` is UI-agnostic. `open()` and `reply()` are
  generators of text chunks; `server.py` is the whole of what a web front end needed,
  and a WhatsApp one would consume the same API.
- **Analysing uploaded reports** — implement `analyse()` in `medbot/analysis.py` and set
  `AVAILABLE = True`.
