"""
retrieval.py — keyword-based document retrieval for the triage agent.

On startup the loader tries to read markdown files from Google Cloud Storage.
If GCS_BUCKET is not set, or if GCS is unreachable, it falls back to the
local docs/ folder so the app keeps working in development without any cloud setup.

Retrieval is intentionally simple: documents are split into paragraphs, each
paragraph is scored by word overlap with the query, and the top results are returned.
No vector database or ML models are used.
"""

from __future__ import annotations

import logging
import os
import re
import string
from pathlib import Path

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths and limits
# ---------------------------------------------------------------------------

# Local docs folder — used when GCS is not configured or unavailable.
_DOCS_DIR = Path(__file__).resolve().parents[1] / "docs"

# Maximum number of top chunks returned by search_docs().
_TOP_N = 3

# Minimum chunk length in characters — filters out lone headings or blank lines.
_MIN_CHUNK_LENGTH = 40


# ---------------------------------------------------------------------------
# Chunking helpers — shared by both loaders
# ---------------------------------------------------------------------------

def _split_into_chunks(text: str, source: str) -> list[tuple[str, str]]:
    """
    Split a markdown document into paragraph-level chunks.

    Splits on two or more consecutive newlines (blank lines between paragraphs).
    Section headings (lines starting with #) are not stored as separate chunks —
    instead, each heading is prepended to the body paragraph that follows it.
    This means the heading keywords (e.g. "Standard Hours") are part of the
    searchable text of the chunk, which improves keyword matching.

    Example: "## Standard Hours" + body → "Standard Hours: Greenfield offices..."

    Returns a list of (chunk_text, source_filename) tuples.
    """
    raw_chunks = re.split(r"\n{2,}", text)
    result: list[tuple[str, str]] = []
    current_heading = ""

    for raw in raw_chunks:
        clean = raw.strip()
        if not clean:
            continue
        if clean.startswith("#"):
            # Strip all leading # characters and whitespace to get plain heading text.
            current_heading = clean.lstrip("#").strip()
        elif len(clean) >= _MIN_CHUNK_LENGTH:
            # Prepend the most recent heading so its words are searchable.
            body = f"{current_heading}: {clean}" if current_heading else clean
            result.append((body, source))

    return result


# ---------------------------------------------------------------------------
# Local loader — reads markdown files from the local docs/ folder
# ---------------------------------------------------------------------------

def _load_chunks_local() -> list[tuple[str, str]]:
    """
    Read all .md files from the local docs/ folder and return chunks.
    Used in development and as a fallback when GCS is unavailable.
    """
    chunks: list[tuple[str, str]] = []
    for md_file in sorted(_DOCS_DIR.glob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        chunks.extend(_split_into_chunks(text, md_file.name))
    return chunks


# ---------------------------------------------------------------------------
# GCS loader — reads markdown files from Google Cloud Storage
# ---------------------------------------------------------------------------

def _load_chunks_gcs(bucket_name: str, prefix: str) -> list[tuple[str, str]]:
    """
    Download all .md objects from a GCS bucket and return chunks.

    Uses Application Default Credentials — the same credentials set up by
    `gcloud auth application-default login`, so no extra auth config is needed.

    Args:
        bucket_name: Name of the GCS bucket (e.g. "gts-triage-docs").
        prefix: Object prefix to filter by (e.g. "docs/"). Can be empty.

    Returns:
        List of (chunk_text, object_name) tuples, one entry per paragraph.

    Raises:
        Exception: Any GCS error (auth failure, bucket not found, network).
                   The caller handles this and falls back to local.
    """
    from google.cloud import storage  # imported here so missing package fails loudly

    client = storage.Client()
    bucket = client.bucket(bucket_name)

    chunks: list[tuple[str, str]] = []
    blobs = list(bucket.list_blobs(prefix=prefix))

    if not blobs:
        logger.warning(
            "GCS bucket '%s' with prefix '%s' returned no objects.", bucket_name, prefix
        )
        return chunks

    for blob in blobs:
        if not blob.name.endswith(".md"):
            continue  # skip non-markdown files
        text = blob.download_as_text(encoding="utf-8")
        # Use just the filename portion as the source label (not the full GCS path).
        source_name = blob.name.split("/")[-1]
        chunks.extend(_split_into_chunks(text, source_name))

    logger.info("Loaded %d chunks from GCS bucket '%s'.", len(chunks), bucket_name)
    return chunks


# ---------------------------------------------------------------------------
# Main loader — tries GCS, falls back to local
# ---------------------------------------------------------------------------

def _load_chunks() -> list[tuple[str, str]]:
    """
    Load document chunks from GCS if configured, otherwise from local docs/.

    Reads GCS_BUCKET and GCS_PREFIX from environment variables.
    If GCS_BUCKET is blank or GCS raises any error, local docs/ is used instead.
    """
    bucket_name = os.getenv("GCS_BUCKET", "").strip()

    if not bucket_name:
        # GCS not configured — use local files (normal for development).
        return _load_chunks_local()

    prefix = os.getenv("GCS_PREFIX", "").strip()

    try:
        return _load_chunks_gcs(bucket_name, prefix)
    except Exception as exc:
        # GCS failed (auth error, missing bucket, network issue, etc.).
        # Log a warning and serve from local docs/ so the app stays up.
        logger.warning(
            "GCS load failed (%s: %s). Falling back to local docs/.",
            type(exc).__name__,
            exc,
        )
        return _load_chunks_local()


# ---------------------------------------------------------------------------
# Scoring and tokenisation
# ---------------------------------------------------------------------------

def _tokenise(query: str) -> list[str]:
    """
    Lowercase and split the query into words, stripping punctuation.
    Short stop-words (length <= 2) are removed to reduce noise.
    """
    translator = str.maketrans("", "", string.punctuation)
    words = query.lower().translate(translator).split()
    return [w for w in words if len(w) > 2]


def _score(chunk: str, query_words: list[str]) -> int:
    """
    Count how many query words appear in the chunk (case-insensitive).
    Higher score = more likely to be relevant.
    """
    chunk_lower = chunk.lower()
    return sum(1 for word in query_words if word in chunk_lower)


# ---------------------------------------------------------------------------
# Public ADK tool
# ---------------------------------------------------------------------------

def search_docs(query: str) -> str:
    """
    Search the knowledge base for chunks relevant to the query.

    Loads documents from GCS if configured, otherwise from local docs/.
    Returns a formatted string of the top matching snippets and their
    source filenames. If nothing matches, returns a message saying so.

    This function is registered as an ADK tool in agent.py.
    """
    if not query or not query.strip():
        return "No query provided. Please supply a search term."

    query_words = _tokenise(query)
    if not query_words:
        return "Query contained no searchable words."

    chunks = _load_chunks()
    if not chunks:
        return "No documents found in the knowledge base."

    # Score every chunk; keep only those with at least one matching word.
    scored = [
        (chunk_text, source, _score(chunk_text, query_words))
        for chunk_text, source in chunks
    ]
    scored.sort(key=lambda x: x[2], reverse=True)
    top = [(text, src) for text, src, score in scored[:_TOP_N] if score > 0]

    if not top:
        return "No relevant information found in the knowledge base for that query."

    parts = []
    for i, (text, src) in enumerate(top, start=1):
        parts.append(f"[{i}] Source: {src}\n{text}")

    return "\n\n".join(parts)
