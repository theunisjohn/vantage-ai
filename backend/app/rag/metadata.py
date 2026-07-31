"""Metadata carriers + derived-analysis helpers for the ingestion pipeline.

Extractors produce an ``ExtractResult`` (ordered segments + doc-level
metadata). The chunker consumes segments and emits ``ChunkPiece`` records
that preserve the segment's ``page_number`` / ``section_title``. Ingestion
merges storage-level, parser-level and derived metadata into the shape
documented in [docs/plan].
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field


@dataclass
class Segment:
    text: str
    page_number: int | None = None
    section_title: str | None = None
    metadata: dict = field(default_factory=dict)


@dataclass
class ExtractResult:
    segments: list[Segment]
    metadata: dict = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        return "\n\n".join(s.text for s in self.segments if s.text)


@dataclass
class ChunkPiece:
    text: str
    chunk_index: int
    page_number: int | None = None
    section_title: str | None = None
    metadata: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Tier 3 — derived analysis
# ---------------------------------------------------------------------------

_WHITESPACE_RE = re.compile(r"\s+")


def detect_language(text: str) -> str | None:
    """Return ISO 639-1 code, or None if input is too short / detection fails."""
    snippet = (text or "").strip()
    if len(snippet) < 20:
        return None
    try:
        from langdetect import DetectorFactory, detect

        DetectorFactory.seed = 0  # deterministic across runs
        return detect(snippet[:5000])
    except Exception:
        return None


def text_stats(text: str) -> dict:
    body = text or ""
    return {
        "char_count": len(body),
        "word_count": len(body.split()),
    }


def normalized_hash(text: str) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", (text or "").strip().lower())
    return hashlib.sha256(collapsed.encode("utf-8", errors="replace")).hexdigest()


def derive_metadata(text: str) -> dict:
    stats = text_stats(text)
    return {
        "language": detect_language(text),
        "char_count": stats["char_count"],
        "word_count": stats["word_count"],
        "normalized_hash": normalized_hash(text),
    }
