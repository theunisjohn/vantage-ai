"""Shared helpers used by every splitter so piece metadata stays consistent."""

from __future__ import annotations

import re

from ..metadata import ChunkPiece, Segment


_SINGLE_NL_RE = re.compile(r"(?<!\n)\n(?!\n)")
_MULTISPACE_RE = re.compile(r"[ \t]{2,}")


def reflow_paragraph_newlines(text: str) -> str:
    """Collapse single newlines to spaces; preserve ``\\n\\n`` paragraph breaks.

    pysbd (used by sentence/semantic splitters) treats bare ``\\n`` as a
    potential sentence terminator, which mis-fires on PDF soft-wrapped
    lines like ``"…that was\\nwrapped onto two lines."``. Reflowing
    before sentence detection restores sentence integrity without
    destroying paragraph structure.
    """
    if not text:
        return text
    out = _SINGLE_NL_RE.sub(" ", text)
    return _MULTISPACE_RE.sub(" ", out)


def make_piece(
    segment: Segment,
    segment_index: int,
    chunk_index: int,
    text: str,
    char_start: int | None,
    char_end: int | None,
) -> ChunkPiece:
    meta: dict = {"segment_index": segment_index}
    if char_start is not None and char_end is not None:
        meta["char_offset_start"] = char_start
        meta["char_offset_end"] = char_end
        meta["char_count"] = char_end - char_start
    else:
        meta["char_count"] = len(text)
    if segment.metadata:
        meta["segment_metadata"] = dict(segment.metadata)
    return ChunkPiece(
        text=text,
        chunk_index=chunk_index,
        page_number=segment.page_number,
        section_title=segment.section_title,
        metadata=meta,
    )
