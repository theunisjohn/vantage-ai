"""Centralised text-cleaning pass applied between extract and chunk.

The pipeline is intentionally conservative: NFKC canonicalisation,
control/zero-width stripping, whitespace collapse, and PDF soft-wrap
hyphen repair. Opinionated transforms (smart-quote ASCII-ification,
repeated-punctuation collapse, page-header removal) are deliberately
out of scope — add them behind explicit opt-in knobs if needed.
"""

from __future__ import annotations

import re
import unicodedata

_CTRL_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F]")
_ZW_RE = re.compile(r"[\u200B\u200C\u200D\u2060\uFEFF]")
_PDF_HYPHEN_RE = re.compile(r"([a-z])-\n([a-z])")
_INLINE_WS_RE = re.compile(r"[ \t\u00A0]+")
_BLANK_RUN_RE = re.compile(r"\n{3,}")


def clean_text(text: str, *, doc_type: str | None = None) -> str:
    if not text:
        return text
    text = unicodedata.normalize("NFKC", text)
    text = _CTRL_RE.sub("", text)
    text = _ZW_RE.sub("", text)
    if (doc_type or "").endswith("pdf"):
        text = _PDF_HYPHEN_RE.sub(r"\1\2", text)
    lines = [_INLINE_WS_RE.sub(" ", ln).rstrip() for ln in text.split("\n")]
    text = "\n".join(lines)
    text = _BLANK_RUN_RE.sub("\n\n", text)
    return text.strip()
