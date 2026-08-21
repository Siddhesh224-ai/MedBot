"""Embedder — wraps the Google Gemini text-embedding API.

Uses ``gemini-embedding-2`` (768 dimensions).  Two task types are used:

* ``RETRIEVAL_DOCUMENT`` — when embedding chunks at ingest time.  Optimised
  for the document side of asymmetric retrieval.
* ``RETRIEVAL_QUERY``   — when embedding a patient query at retrieval time.
  Optimised for the question side.

Usage::

    from medbot.services.embedder import Embedder

    emb = Embedder()
    vectors = emb.embed_documents(["chunk one", "chunk two"])
    query_vec = emb.embed_query("What are red flags for chest pain?")
"""

from __future__ import annotations

import os
import time
from typing import Literal

from google import genai
from google.genai import types

from ..config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL

# Gemini free tier allows 1 500 embedding requests/minute.
# Batch size of 100 keeps us well inside that.
_BATCH_SIZE    = 100
_RETRY_WAIT_S  = 5     # seconds to wait after a rate-limit error before retrying
_MAX_RETRIES   = 3


class Embedder:
    """Thin wrapper around the Gemini embedding API."""

    def __init__(self, api_key: str | None = None):
        key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError(
                "No GEMINI_API_KEY found. Set it in .env or pass api_key= explicitly."
            )
        self._client = genai.Client(api_key=key)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of document chunks for storage (batched automatically).

        Args:
            texts: Raw text strings to embed.

        Returns:
            A list of 768-dimensional float vectors, one per input text.
        """
        return self._embed_batch(texts, task_type="RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        """Embed a single search query for retrieval.

        Args:
            text: The question or patient complaint to embed.

        Returns:
            A single 768-dimensional float vector.
        """
        return self._embed_batch([text], task_type="RETRIEVAL_QUERY")[0]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _embed_batch(
        self,
        texts: list[str],
        task_type: Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"],
    ) -> list[list[float]]:
        """Embed texts in batches, with retry on rate-limit errors."""
        all_vectors: list[list[float]] = []

        for batch_start in range(0, len(texts), _BATCH_SIZE):
            batch = texts[batch_start : batch_start + _BATCH_SIZE]
            vectors = self._call_api(batch, task_type)
            all_vectors.extend(vectors)

            # Polite pause between batches so we don't spike the quota.
            if batch_start + _BATCH_SIZE < len(texts):
                time.sleep(0.5)

        return all_vectors

    def _call_api(
        self,
        texts: list[str],
        task_type: str,
    ) -> list[list[float]]:
        """Call the Gemini embedding API for each text individually."""
        vectors: list[list[float]] = []
        for text in texts:
            for attempt in range(1, _MAX_RETRIES + 1):
                try:
                    response = self._client.models.embed_content(
                        model=EMBEDDING_MODEL,
                        contents=text,
                        config=types.EmbedContentConfig(
                            task_type=task_type,
                            output_dimensionality=EMBEDDING_DIMENSIONS,
                        ),
                    )
                    vectors.append(response.embeddings[0].values)
                    break
                except Exception as exc:
                    msg = str(exc)
                    is_rate_limit = "429" in msg or "RESOURCE_EXHAUSTED" in msg
                    if is_rate_limit and attempt < _MAX_RETRIES:
                        print(
                            f"[embedder] Rate limited — waiting {_RETRY_WAIT_S}s "
                            f"(attempt {attempt}/{_MAX_RETRIES}) …"
                        )
                        time.sleep(_RETRY_WAIT_S * attempt)
                        continue
                    raise RuntimeError(
                        f"Embedding API failed after {attempt} attempt(s): {exc}"
                    ) from exc
        return vectors
