"""Sentence-aware splitter using pysbd for boundary detection.

Sentences are detected per segment, then greedy-packed into windows whose
total character count stays ≤ ``size``. Overlap is realised by backing up
whole sentences whose combined length is ≤ ``overlap`` — windows never cut
mid-sentence, and overlapping preambles are aligned on sentence boundaries.
"""

from __future__ import annotations

from ...llm.base import EmbeddingClient
from ...llm.tokenizers import Tokenizer
from ..chunker import register
from ..metadata import ChunkPiece, Segment
from ._common import make_piece, reflow_paragraph_newlines


class SentenceSplitter:
    async def split(
        self,
        segments: list[Segment],
        *,
        config: dict,
        embed_client: EmbeddingClient | None = None,
        tokenizer: Tokenizer | None = None,
    ) -> list[ChunkPiece]:
        import pysbd

        size = int(config.get("size", 1000))
        overlap = int(config.get("overlap", 150))
        language = str(config.get("language") or "en")
        if size <= 0:
            raise ValueError("chunk size must be > 0")
        if overlap < 0 or overlap >= size:
            raise ValueError("overlap must be in [0, size)")

        seg_tool = pysbd.Segmenter(language=language, clean=False, char_span=True)

        pieces: list[ChunkPiece] = []
        running_idx = 0

        for seg_idx, segment in enumerate(segments):
            text = reflow_paragraph_newlines((segment.text or "").strip())
            if not text:
                continue

            sentences = _segment_with_spans(seg_tool, text)
            if not sentences:
                continue

            for piece_text, start, end in _pack_sentences(sentences, size, overlap):
                pieces.append(make_piece(
                    segment, seg_idx, running_idx, piece_text, start, end,
                ))
                running_idx += 1

        return pieces


def _segment_with_spans(seg_tool, text: str) -> list[tuple[str, int, int]]:
    out: list[tuple[str, int, int]] = []
    for span in seg_tool.segment(text):
        s_text = getattr(span, "sent", None) or str(span)
        s_start = int(getattr(span, "start", 0))
        s_end = int(getattr(span, "end", s_start + len(s_text)))
        s_text = s_text.strip()
        if s_text:
            out.append((s_text, s_start, s_end))
    return out


def _pack_sentences(
    sentences: list[tuple[str, int, int]], size: int, overlap: int,
) -> list[tuple[str, int, int]]:
    """Greedy-pack sentences into ≤``size``-char windows with sentence-aligned overlap."""
    out: list[tuple[str, int, int]] = []
    i = 0
    n = len(sentences)

    while i < n:
        buf: list[tuple[str, int, int]] = []
        buf_len = 0
        j = i
        while j < n:
            s_text, s_start, s_end = sentences[j]
            sep_len = 1 if buf else 0  # " " between sentences
            projected = buf_len + sep_len + len(s_text)
            if buf and projected > size:
                break
            buf.append((s_text, s_start, s_end))
            buf_len = projected if buf_len else len(s_text)
            j += 1

        if not buf:
            # A single sentence exceeds ``size``; emit it whole rather than mid-word cut.
            s_text, s_start, s_end = sentences[i]
            out.append((s_text, s_start, s_end))
            i += 1
            continue

        piece_text = " ".join(p[0] for p in buf)
        out.append((piece_text, buf[0][1], buf[-1][2]))

        if j >= n:
            break

        # Back up whole sentences to form overlap preamble for next window.
        back_len = 0
        k = len(buf)
        while k > 0:
            cand_text, _, _ = buf[k - 1]
            cand_add = len(cand_text) + (1 if k < len(buf) else 0)
            if back_len + cand_add > overlap:
                break
            back_len += cand_add
            k -= 1
        next_i = i + k if k > 0 else j
        i = max(next_i, i + 1)

    return out


register("sentence", SentenceSplitter())
