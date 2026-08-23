"""Central knobs. Change things here, not scattered through the code."""

from __future__ import annotations

import os
from pathlib import Path

# --- Models -----------------------------------------------------------------
# Run `python -m medbot --list-models` to see exactly what your API key can
# reach, then change these. Model availability differs between keys and tiers,
# so treat the defaults below as a starting point rather than gospel.
#
# These two sit on SEPARATE free-tier quota buckets, deliberately. The interview
# is the chatty part — one request per patient message, ~16 in a visit — so it
# runs on flash-lite, which has the headroom. The report is a single call at the
# end, so it can afford the tighter-quota model that reasons better. Putting both
# on one model means a normal visit exhausts that model's allowance and the
# report — the actual deliverable — is the request that gets refused.
INTERVIEW_MODEL = "gemini-3.1-flash-lite"
INTERVIEW_THINKING = "LOW"
INTERVIEW_MAX_TOKENS = 2000

# One structured call made after the chief complaint is known. It is not used
# on subsequent patient turns.
QUESTION_PLANNER_MODEL = os.environ.get("QUESTION_PLANNER_MODEL", INTERVIEW_MODEL)
QUESTION_PLANNER_MAX_TOKENS = 3000

REPORT_MODEL = "gemini-2.5-flash"
REPORT_THINKING = "HIGH"
# Thinking tokens are drawn from this budget too, so leave real headroom —
# a tight limit here shows up as a truncated or empty report, not an error.
REPORT_MAX_TOKENS = 8192

# Language detection is a trivial classification job.
DETECT_MODEL = "gemini-3.1-flash-lite"
PERIODIC_EXTRACTION_MODEL = os.environ.get("PERIODIC_EXTRACTION_MODEL", REPORT_MODEL)
PERIODIC_EXTRACTION_MAX_TOKENS = 5000
PERIODIC_EXTRACTION_INTERVAL = 3

SOAP_MODEL = os.environ.get("SOAP_MODEL", REPORT_MODEL)
SOAP_MAX_TOKENS = 4000

# `thinking_level` is the Gemini 3.x control. If you drop back to a 2.5 model,
# switch to a token budget instead — see _thinking() in interview.py.
THINKING_LEVELS = ("MINIMAL", "LOW", "MEDIUM", "HIGH")

# --- Embeddings (RAG) -------------------------------------------------------
# Used by medbot/services/embedder.py and medbot/services/vector_store.py
EMBEDDING_MODEL      = "gemini-embedding-2"   # Google Gemini embedding model
EMBEDDING_DIMENSIONS = 768                     # Dimension of the embedding vector
VECTOR_SEARCH_TOP_K  = 5                       # Default number of results to return

# --- Interview limits -------------------------------------------------------
# A hard stop so a confused or looping conversation cannot run forever.
MAX_PATIENT_TURNS = 40

# --- Output -----------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SESSIONS_DIR = Path(os.environ.get("MEDBOT_SESSIONS_DIR", PROJECT_ROOT / "sessions"))

# Language the doctor's report is written in, unless overridden on the CLI.
DEFAULT_REPORT_LANGUAGE = "en"

# --- Voice (TTS + STT) -------------------------------------------------------
# Set VOICE_ENABLED=false to hide the voice toggle entirely in the UI.
VOICE_ENABLED = os.environ.get("VOICE_ENABLED", "true").lower() not in ("0", "false", "")

# ElevenLabs TTS
# Model: eleven_multilingual_v2 handles all 18 languages in the registry.
# Voice ID: override with your own cloned/purchased voice.
ELEVENLABS_MODEL_ID = os.environ.get("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2")
ELEVENLABS_VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")

# Deepgram STT
# nova-3 is Deepgram's most accurate multilingual model (2024+).
DEEPGRAM_MODEL = os.environ.get("DEEPGRAM_MODEL", "nova-3")
