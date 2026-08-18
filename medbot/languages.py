"""Language registry.

Multi-lingual support is a first-class part of the design, not a translation
layer bolted on afterwards: the model is told which language to speak, and it
speaks it. Adding a language is one line in ``LANGUAGES`` — nothing else in the
codebase needs to change.
"""

from __future__ import annotations

from dataclasses import dataclass

from google.genai import types

from .config import DETECT_MODEL


@dataclass(frozen=True)
class Language:
    code: str
    english_name: str
    native_name: str
    # Shown in the CLI language picker, in the language itself.
    greeting: str


LANGUAGES: dict[str, Language] = {
    "en": Language("en", "English", "English", "Hello"),
    "es": Language("es", "Spanish", "Español", "Hola"),
    "hi": Language("hi", "Hindi", "हिन्दी", "नमस्ते"),
    "bn": Language("bn", "Bengali", "বাংলা", "নমস্কার"),
    "mr": Language("mr", "Marathi", "मराठी", "नमस्कार"),
    "ta": Language("ta", "Tamil", "தமிழ்", "வணக்கம்"),
    "te": Language("te", "Telugu", "తెలుగు", "నమస్కారం"),
    "kn": Language("kn", "Kannada", "ಕನ್ನಡ", "ನಮಸ್ಕಾರ"),
    "gu": Language("gu", "Gujarati", "ગુજરાતી", "નમસ્તે"),
    "ur": Language("ur", "Urdu", "اردو", "السلام علیکم"),
    "ar": Language("ar", "Arabic", "العربية", "مرحبا"),
    "fr": Language("fr", "French", "Français", "Bonjour"),
    "pt": Language("pt", "Portuguese", "Português", "Olá"),
    "de": Language("de", "German", "Deutsch", "Hallo"),
    "zh": Language("zh", "Chinese (Simplified)", "简体中文", "你好"),
    "ja": Language("ja", "Japanese", "日本語", "こんにちは"),
    "ru": Language("ru", "Russian", "Русский", "Здравствуйте"),
    "id": Language("id", "Indonesian", "Bahasa Indonesia", "Halo"),
}

DEFAULT_LANGUAGE = LANGUAGES["en"]


def resolve(value: str | None) -> Language | None:
    """Resolve a code ("hi"), an English name ("Hindi") or a native name.

    Returns ``None`` for ``"auto"`` / ``None`` so the caller can fall back to
    detection from the patient's first message.
    """
    if not value or value.strip().lower() in {"auto", "detect"}:
        return None

    needle = value.strip().lower()
    if needle in LANGUAGES:
        return LANGUAGES[needle]
    for lang in LANGUAGES.values():
        if needle in (lang.english_name.lower(), lang.native_name.lower()):
            return lang
    raise ValueError(
        f"Unknown language {value!r}. Known: {', '.join(sorted(LANGUAGES))} (or 'auto')."
    )


def detect(client, text: str) -> Language:
    """Guess the patient's language from their first message.

    Falls back to English on anything unexpected — a wrong guess is recoverable
    (the patient can just keep writing and the interviewer follows them), a
    crash at the front door is not.
    """
    catalogue = ", ".join(f"{code}={lang.english_name}" for code, lang in LANGUAGES.items())
    try:
        response = client.models.generate_content(
            model=DETECT_MODEL,
            contents=text,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You identify the language of a message. Reply with the language code "
                    f"only, nothing else. Valid codes: {catalogue}. If the language is not "
                    "in the list or you are unsure, reply 'en'."
                ),
                max_output_tokens=16,
                # Detection is pattern-matching, not reasoning — don't pay for thought.
                thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
            ),
        )
        guess = (response.text or "").strip().lower()[:2]
        return LANGUAGES.get(guess, DEFAULT_LANGUAGE)
    except Exception:
        return DEFAULT_LANGUAGE
