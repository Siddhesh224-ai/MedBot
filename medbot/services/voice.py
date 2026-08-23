"""Voice I/O — ElevenLabs TTS and Deepgram STT.

Both functions are thin wrappers so the rest of the codebase never imports
an SDK directly. Swap providers by editing only this file.

TTS: ElevenLabs streaming API (eleven_multilingual_v2 model).
STT: Deepgram pre-recorded transcription (nova-3 model).
"""

from __future__ import annotations

import os
from typing import Iterator


# ---------------------------------------------------------------------------
# TTS — ElevenLabs
# ---------------------------------------------------------------------------

def synthesize_stream(text: str, language_code: str) -> Iterator[bytes]:
    """Yield raw MP3 audio chunks for *text* using ElevenLabs TTS.

    Streaming is preferred so the browser can start playing before the full
    response arrives, keeping perceived latency low.

    Args:
        text: The bot reply to speak.
        language_code: BCP-47 / ISO-639 code (e.g. ``"hi"``, ``"en"``).

    Yields:
        Raw MP3 bytes chunks as they arrive from the ElevenLabs API.

    Raises:
        RuntimeError: When ELEVENLABS_API_KEY is not configured.
    """
    api_key = os.environ.get("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set.")

    from elevenlabs.client import ElevenLabs

    voice_id = _elevenlabs_voice_id()
    model_id = os.environ.get("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2")

    el_client = ElevenLabs(api_key=api_key)
    audio_stream = el_client.text_to_speech.stream(
        text=text,
        voice_id=voice_id,
        model_id=model_id,
    )
    for chunk in audio_stream:
        if isinstance(chunk, bytes) and chunk:
            yield chunk


def synthesize_bytes(text: str, language_code: str) -> bytes:
    """Convenience wrapper — collect all chunks and return as one bytes object."""
    return b"".join(synthesize_stream(text, language_code))


def _elevenlabs_voice_id() -> str:
    """Return the configured voice ID, falling back to a sensible multilingual default."""
    return os.environ.get("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")


# ---------------------------------------------------------------------------
# STT — Deepgram
# ---------------------------------------------------------------------------

def transcribe_audio(audio_bytes: bytes, language_code: str) -> str:
    """Transcribe *audio_bytes* (WebM/WAV/OGG from the browser) to text.

    Uses Deepgram nova-3 model, which handles 30+ languages including all of
    the language codes defined in ``medbot.languages``.

    Args:
        audio_bytes: Raw audio from the browser's MediaRecorder.
        language_code: ISO-639 language code (e.g. ``"hi"``, ``"ta"``).

    Returns:
        The transcribed text string, or an empty string on silence/failure.

    Raises:
        RuntimeError: When DEEPGRAM_API_KEY is not configured.
    """
    api_key = os.environ.get("DEEPGRAM_API_KEY")
    if not api_key:
        raise RuntimeError("DEEPGRAM_API_KEY is not set.")

    from deepgram import DeepgramClient

    dg_client = DeepgramClient()  # reads DEEPGRAM_API_KEY from env automatically
    model = os.environ.get("DEEPGRAM_MODEL", "nova-3")

    response = dg_client.listen.v1.media.transcribe_file(
        request=audio_bytes,
        model=model,
        language=language_code,
        smart_format=True,
        punctuate=True,
    )

    try:
        return response.results.channels[0].alternatives[0].transcript or ""
    except (AttributeError, IndexError):
        return ""
