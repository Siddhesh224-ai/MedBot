"""Terminal front end.

    python -m medbot                    # pick a language, then talk
    python -m medbot --lang hi          # start straight in Hindi
    python -m medbot --lang auto        # detect from the first thing the patient types
    python -m medbot --report-lang es   # write the doctor's report in Spanish
    python -m medbot --list-models      # what this API key can reach
"""

from __future__ import annotations

import argparse
import os
import sys

from .config import DEFAULT_REPORT_LANGUAGE, SESSIONS_DIR
from .interview import Interview
from .languages import LANGUAGES, Language, detect, resolve
from . import report as report_mod
from . import storage

# --- terminal helpers -------------------------------------------------------
_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def bold(t: str) -> str:
    return _c("1", t)


def dim(t: str) -> str:
    return _c("2", t)


def cyan(t: str) -> str:
    return _c("36", t)


def red(t: str) -> str:
    return _c("31;1", t)


def green(t: str) -> str:
    return _c("32", t)



def choose_language() -> Language | None:
    """Returns the chosen language, or None to mean 'detect from the first message'."""
    print(bold("\nChoose a language / भाषा चुनें / Elija un idioma:\n"))
    options = list(LANGUAGES.values())
    for i, lang in enumerate(options, 1):
        print(f"  {i:>2}. {lang.native_name}  {dim(lang.english_name)}")
    print(f"  {len(options) + 1:>2}. {dim('Detect from what I type')}")

    while True:
        raw = input(bold("\n> ")).strip()
        if raw.isdigit():
            n = int(raw)
            if 1 <= n <= len(options):
                return options[n - 1]
            if n == len(options) + 1:
                return None
        try:
            found = resolve(raw)
        except ValueError:
            found = None
        if found:
            return found
        print(dim("Sorry, I did not recognise that. Enter a number from the list."))


def stream_assistant(chunks) -> None:
    print(cyan("\nAssistant: "), end="", flush=True)
    for chunk in chunks:
        print(chunk, end="", flush=True)
    print()


def run(args: argparse.Namespace) -> int:
    try:
        from google import genai
        from google.genai import errors
    except ImportError:
        print(red("The 'google-genai' package is not installed. Run: pip install -r requirements.txt"))
        return 1

    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass

    if not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")):
        print(red("No GEMINI_API_KEY found."))
        print(dim("Put it in a .env file (see .env.example) or export it. "
                  "Get a key at https://aistudio.google.com/apikey"))
        return 1

    client = genai.Client()

    if args.list_models:
        return list_models(client)

    # Language: explicit flag, interactive picker, or detection from turn one.
    language = resolve(args.lang)
    detect_from_first_message = language is None
    if language is None and args.lang is None and sys.stdin.isatty():
        language = choose_language()
        detect_from_first_message = language is None

    report_language = resolve(args.report_lang) or LANGUAGES[DEFAULT_REPORT_LANGUAGE]

    if detect_from_first_message:
        print(dim("\nType your first message in any language and I will follow it.\n"))
        first_message = input(bold("You: ")).strip()
        if not first_message:
            print(dim("Nothing entered. Goodbye."))
            return 0
        language = detect(client, first_message)
        print(dim(f"(Continuing in {language.native_name})"))
    else:
        first_message = None

    interview = Interview(client=client, language=language, patient_name=args.name)

    print(dim("\n" + "─" * 70))
    print(dim("Intake assistant · not a doctor · does not diagnose or give treatment"))
    print(dim("Type 'quit' at any point to stop and write the report from what we have."))
    print(dim("─" * 70))

    upload_asks = 0

    def check_uploads() -> None:
        """The terminal cannot take a file. Tell the patient where to put it."""
        nonlocal upload_asks
        if len(interview.upload_requests) > upload_asks:
            print(dim("\n  (Reports cannot be attached in the terminal. Copy the files into "
                      "the\n   session folder printed at the end, or use the web check-in.)"))
            upload_asks = len(interview.upload_requests)

    try:
        stream_assistant(interview.open())
        check_uploads()

        if first_message is not None:
            print(f"\n{bold('You:')} {first_message}")
            stream_assistant(interview.reply(first_message))
            check_uploads()

        while not interview.finished:
            try:
                patient_text = input(bold("\nYou: ")).strip()
            except EOFError:
                break
            if not patient_text:
                continue
            if patient_text.lower() in {"quit", "exit", "stop"}:
                break
            stream_assistant(interview.reply(patient_text))
            check_uploads()

    except KeyboardInterrupt:
        print(dim("\n\nStopped."))
    except errors.ClientError as exc:
        print(red(f"\nThe Gemini API rejected the request: {exc}"))
        if getattr(exc, "code", None) in (401, 403):
            print(dim("Check that GEMINI_API_KEY is valid."))
        elif getattr(exc, "code", None) == 404:
            print(dim("That usually means the configured model is not available to your "
                      "key. Run `python -m medbot --list-models` and update medbot/config.py."))
        if interview.patient_turns == 0:
            return 1
        print(dim("Writing the report from the part of the conversation we have."))
    except errors.ServerError as exc:
        print(red(f"\nThe Gemini API had a server-side error: {exc}"))
        if interview.patient_turns == 0:
            return 1
        print(dim("Writing the report from the part of the conversation we have."))
    except errors.APIError as exc:
        print(red(f"\nGemini API error: {exc}"))
        if interview.patient_turns == 0:
            return 1
        print(dim("Writing the report from the part of the conversation we have."))

    return finish(client, interview, report_language)


def list_models(client) -> int:
    """Show what this API key can actually reach, so config.py can be set with confidence."""
    print(bold("\nModels available to this key that support generateContent:\n"))
    try:
        found = 0
        for model in client.models.list():
            actions = getattr(model, "supported_actions", None) or []
            if actions and "generateContent" not in actions:
                continue
            name = (model.name or "").removeprefix("models/")
            print(f"  {name:<45} {dim(model.display_name or '')}")
            found += 1
        if not found:
            print(dim("  (none reported)"))
    except Exception as exc:
        print(red(f"Could not list models: {exc}"))
        return 1
    print(dim("\nSet INTERVIEW_MODEL / REPORT_MODEL / DETECT_MODEL in medbot/config.py."))
    return 0


def finish(client, interview: Interview, report_language: Language) -> int:
    directory = storage.session_dir(interview.patient_name)

    if interview.patient_turns == 0:
        print(dim("\nNo conversation to report on. Nothing saved."))
        directory.rmdir()
        return 0

    print(dim("\nWriting the report for your doctor…"))
    report = None
    markdown = None
    try:
        report = report_mod.generate(
            client, interview, report_language, interview.patient_name
        )
        markdown = report_mod.render_markdown(report, interview)
    except Exception as exc:  # the transcript is still worth keeping
        print(red(f"\nCould not produce the report: {exc}"))

    written = storage.save(directory, interview, report, markdown)

    print(green("\nSaved:"))
    for label, path in written.items():
        print(f"  {label:<10} {path}")

    if report:
        print(dim("\n" + "─" * 70))
        print(f"{bold('Summary for the doctor:')} {report.one_line_summary}")
        print(dim("─" * 70))

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="medbot",
        description=(
            "Talk to a patient before their appointment and write a summary for the doctor."
        ),
    )
    parser.add_argument(
        "--lang",
        help="Language to talk to the patient in: a code (hi), a name (Hindi), or 'auto'. "
        "Omit for an interactive picker.",
    )
    parser.add_argument(
        "--report-lang",
        default=DEFAULT_REPORT_LANGUAGE,
        help=f"Language of the doctor's report (default: {DEFAULT_REPORT_LANGUAGE}).",
    )
    parser.add_argument("--name", help="Patient name, if known.")
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="List the models this API key can use, then exit.",
    )
    parser.add_argument(
        "--sessions-dir",
        help=f"Where to save sessions (default: {SESSIONS_DIR}).",
    )
    args = parser.parse_args(argv)

    if args.sessions_dir:
        os.environ["MEDBOT_SESSIONS_DIR"] = args.sessions_dir

    try:
        return run(args)
    except ValueError as exc:
        print(red(str(exc)))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
