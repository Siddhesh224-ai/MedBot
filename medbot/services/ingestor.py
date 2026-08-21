"""Offline PDF extraction and page-aware guideline chunking."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

import pymupdf
from langchain_text_splitters import RecursiveCharacterTextSplitter

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150


@dataclass(frozen=True)
class ExtractedGuidelineChunk:
    content: str
    page_number: int
    section: str | None
    chunk_index: int


def _section_heading(text: str) -> str | None:
    """Best-effort heading extraction without relying on a PDF's font quirks."""
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" #\t")
        if not line or len(line) > 120:
            continue
        words = line.split()
        if len(words) <= 12 and (
            raw_line.lstrip().startswith("#")
            or line.endswith(":")
            or (line.isupper() and any(char.isalpha() for char in line))
        ):
            return line.rstrip(":")
    return None


def extract_guideline_chunks(pdf_path: str | Path) -> tuple[list[ExtractedGuidelineChunk], int]:
    """Extract a PDF page-by-page so every chunk retains reliable provenance."""
    path = Path(pdf_path)
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise ValueError(f"Guideline path must be an existing PDF: {path}")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n- ", "\n• ", "\n", ". ", " "],
    )
    chunks: list[ExtractedGuidelineChunk] = []

    with pymupdf.open(path) as pdf:
        page_count = len(pdf)
        for page_index, page in enumerate(pdf):
            text = page.get_text("text").strip()
            if not text:
                continue
            section = _section_heading(text)
            for piece in splitter.split_text(text):
                clean = piece.strip()
                if clean:
                    chunks.append(ExtractedGuidelineChunk(
                        content=clean,
                        page_number=page_index + 1,
                        section=section,
                        chunk_index=len(chunks),
                    ))

    return chunks, page_count
