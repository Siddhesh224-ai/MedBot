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

REPORT_MODEL = "gemini-3.5-flash"
REPORT_THINKING = "HIGH"
# Thinking tokens are drawn from this budget too, so leave real headroom —
# a tight limit here shows up as a truncated or empty report, not an error.
REPORT_MAX_TOKENS = 8192

# Language detection is a trivial classification job.
DETECT_MODEL = "gemini-3.1-flash-lite"

# `thinking_level` is the Gemini 3.x control. If you drop back to a 2.5 model,
# switch to a token budget instead — see _thinking() in interview.py.
THINKING_LEVELS = ("MINIMAL", "LOW", "MEDIUM", "HIGH")

# --- Interview limits -------------------------------------------------------
# A hard stop so a confused or looping conversation cannot run forever.
MAX_PATIENT_TURNS = 40

# --- Output -----------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SESSIONS_DIR = Path(os.environ.get("MEDBOT_SESSIONS_DIR", PROJECT_ROOT / "sessions"))

# Language the doctor's report is written in, unless overridden on the CLI.
DEFAULT_REPORT_LANGUAGE = "en"
