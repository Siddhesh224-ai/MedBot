"""CLI script for ingesting medical guideline PDFs into the vector store.

Usage::

    # Single versioned PDF
    python -m medbot.services.ingest_cli --version 2026-01 guidelines/source/2026-01.pdf

    # Multiple PDFs sharing one published version
    python -m medbot.services.ingest_cli --version 2026-01 guidelines/*.pdf

    # Force re-ingest (clears existing chunks for that source first)
    python -m medbot.services.ingest_cli --version 2026-01 --force path/to/guidelines.pdf

    # List all ingested sources
    python -m medbot.services.ingest_cli --list

    # Query the vector store (sanity check)
    python -m medbot.services.ingest_cli --query "red flags for chest pain"
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from .rag_service import RAGService
from ..db.database import get_session


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m medbot.services.ingest_cli",
        description="Ingest medical guideline PDFs into PostgreSQL/pgvector.",
    )
    parser.add_argument(
        "--version",
        help="Guideline version stored with every supplied PDF (required for ingestion).",
    )
    parser.add_argument(
        "--title",
        help="Optional display title (best used when ingesting one PDF).",
    )
    parser.add_argument(
        "pdf_paths",
        nargs="*",
        metavar="PDF",
        help="One or more PDF files to ingest.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Delete existing chunks for the source before re-ingesting.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        dest="list_sources",
        help="List all ingested sources with chunk counts.",
    )
    parser.add_argument(
        "--query",
        metavar="TEXT",
        help="Run a quick retrieval test against the vector store.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        metavar="N",
        help="Number of results to return for --query (default: 5).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    db = get_session()
    rag = RAGService(db)

    # ---- list sources -------------------------------------------------------
    if args.list_sources:
        sources = rag.list_sources()
        if not sources:
            print("No guidelines have been ingested yet.")
            db.close()
            return
        print(f"\n{'Source File':<45} {'Chunks':>7}  Last Ingested")
        print("-" * 75)
        for s in sources:
            ingested = str(s.get("last_ingested_at", ""))[:19]
            print(f"{s['source_file']:<45} {s['chunk_count']:>7}  {ingested}")
        total = sum(s["chunk_count"] for s in sources)
        print(f"\n  {total} total chunks across {len(sources)} source(s).\n")
        db.close()
        return

    # ---- query test ---------------------------------------------------------
    if args.query:
        print(f"\nQuerying: '{args.query}' (top {args.top_k}) …\n")
        results = rag.retrieve(args.query, top_k=args.top_k)
        if not results:
            print("No results returned.  Have you ingested any PDFs yet?")
            db.close()
            return
        for i, r in enumerate(results, 1):
            score = r.get("similarity_score", 0.0)
            section = r.get("section") or ""
            src   = r.get("source_file", "")
            text  = r.get("page_content", "")[:200].replace("\n", " ")
            print(
                f"[{i}] score={score:.3f}  {src} "
                f"version={r['guideline_version']} p.{r['page_number']}  {section}"
            )
            print(f"    {text}…\n")
        db.close()
        return

    # ---- ingest -------------------------------------------------------------
    if not args.pdf_paths:
        print(
            "No PDF paths provided.\n"
            "Run with --help to see usage, or --list to see ingested sources."
        )
        sys.exit(1)
    if not args.version:
        db.close()
        parser_error = "--version is required when ingesting PDFs."
        print(parser_error, file=sys.stderr)
        sys.exit(2)

    total_inserted = 0
    t0 = time.perf_counter()

    for path_str in args.pdf_paths:
        path = Path(path_str)
        if not path.exists():
            print(f"[WARN] File not found: {path_str} — skipping.")
            continue
        if path.suffix.lower() != ".pdf":
            print(f"[WARN] Not a PDF: {path_str} — skipping.")
            continue

        print(f"\n{'='*60}")
        print(f"Ingesting: {path}")
        print(f"{'='*60}")
        try:
            inserted = rag.ingest(
                str(path), version=args.version, title=args.title, force=args.force
            )
            db.commit()
            total_inserted += inserted
        except Exception as exc:
            db.rollback()
            print(f"[ERROR] Failed to ingest {path}: {exc}")

    elapsed = time.perf_counter() - t0
    print(f"\n✅ Done — {total_inserted} chunks stored in {elapsed:.1f}s.\n")
    db.close()


if __name__ == "__main__":
    main()
