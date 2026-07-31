"""Recursive separator splitter.

Tries a cascade of separators from coarse to fine (``\\n\\n``, ``\\n``,
``". "``, ``" "``). For each segment: split on the first separator, greedy
pack runs into windows ≤ ``size`` chars; any piece still larger is recursed
into with the next separator, and the final fallback is a plain character
window. Every chunk stays within its segment.
"""

from __future__ import annotations

from ...llm.base import EmbeddingClient
from ...llm.tokenizers import Tokenizer
from ..chunker import register
from ..metadata import ChunkPiece, Segment
from ._common import make_piece


_DEFAULT_SEPARATORS = ["\n\n", "\n", ". ", " "]


class RecursiveSplitter:
    async def split(
        self,
        segments: list[Segment],
        *,
        config: dict,
        embed_client: EmbeddingClient | None = None,
        tokenizer: Tokenizer | None = None,
    ) -> list[ChunkPiece]:
        size = int(config.get("size", 1000))
        overlap = int(config.get("overlap", 150))
        separators = list(config.get("separators") or _DEFAULT_SEPARATORS)
        if size <= 0:
            raise ValueError("chunk size must be > 0")
        if overlap < 0 or overlap >= size:
            raise ValueError("overlap must be in [0, size)")

        pieces: list[ChunkPiece] = []
        running_idx = 0

        for seg_idx, segment in enumerate(segments):
            text = (segment.text or "").strip()
            if not text:
                continue

            spans = _split_recursive(text, separators, size, overlap)
            for span_text, start, end in spans:
                pieces.append(make_piece(
                    segment, seg_idx, running_idx, span_text, start, end,
                ))
                running_idx += 1

        return pieces


def _split_recursive(
    text: str, separators: list[str], size: int, overlap: int,
) -> list[tuple[str, int, int]]:
    """Return list of (piece_text, abs_start, abs_end) spans within ``text``."""
    if len(text) <= size:
        return [(text, 0, len(text))]

    sep = separators[0] if separators else ""
    rest = separators[1:]

    if not sep:
        return _char_window(text, size, overlap)

    parts = _split_keep_offsets(text, sep)
    if len(parts) <= 1:
        return _split_recursive(text, rest, size, overlap)

    # Greedy-pack consecutive parts (keeping the separator between them) into
    # windows that fit ``size``. Any over-size part is recursed into with the
    # next separator; the stitched-together result preserves absolute offsets.
    out: list[tuple[str, int, int]] = []
    buf: list[tuple[str, int, int]] = []
    buf_len = 0

    def flush() -> None:
        nonlocal buf, buf_len
        if not buf:
            return
        joined = sep.join(p[0] for p in buf)
        out.append((joined, buf[0][1], buf[-1][2]))
        buf = []
        buf_len = 0

    for part_text, p_start, p_end in parts:
        part_len = len(part_text)
        if part_len > size:
            flush()
            for sub_text, sub_start, sub_end in _split_recursive(
                part_text, rest, size, overlap,
            ):
                out.append((sub_text, p_start + sub_start, p_start + sub_end))
            continue

        projected = buf_len + (len(sep) if buf else 0) + part_len
        if projected > size:
            flush()
        buf.append((part_text, p_start, p_end))
        buf_len = len(sep.join(p[0] for p in buf))

    flush()
    return out


def _split_keep_offsets(text: str, sep: str) -> list[tuple[str, int, int]]:
    """Split ``text`` on ``sep`` while preserving absolute (start, end) offsets."""
    out: list[tuple[str, int, int]] = []
    pos = 0
    sep_len = len(sep)
    while True:
        idx = text.find(sep, pos)
        if idx == -1:
            out.append((text[pos:], pos, len(text)))
            return out
        out.append((text[pos:idx], pos, idx))
        pos = idx + sep_len


def _char_window(
    text: str, size: int, overlap: int,
) -> list[tuple[str, int, int]]:
    spans: list[tuple[str, int, int]] = []
    step = size - overlap
    start = 0
    n = len(text)
    while start < n:
        end = min(start + size, n)
        spans.append((text[start:end], start, end))
        if end == n:
            break
        start += step
    return spans


register("recursive", RecursiveSplitter())
