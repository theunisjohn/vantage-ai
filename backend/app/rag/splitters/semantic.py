"""Semantic splitter — breakpoints at high-distance sentence boundaries.

Per segment: sentence-split with pysbd, batch-embed each sentence, compute
cosine distance between consecutive sentences, then split wherever the
distance is at or above the configured percentile threshold. Each group of
sentences between breakpoints becomes one chunk.

The embedding client auto-binds to the data source's configured embedding
provider unless ``chunker.embedding_provider_id`` overrides it.
"""

from __future__ import annotations

import math

from ...llm.base import EmbeddingClient
from ...llm.tokenizers import Tokenizer
from ..chunker import register
from ..metadata import ChunkPiece, Segment
from ._common import make_piece, reflow_paragraph_newlines


class SemanticSplitter:
    async def split(
        self,
        segments: list[Segment],
        *,
        config: dict,
        embed_client: EmbeddingClient | None = None,
        tokenizer: Tokenizer | None = None,
    ) -> list[ChunkPiece]:
        if embed_client is None:
            raise ValueError(
                "semantic splitter requires an embed_client; auto-bind one at "
                "the ingestion layer or override via chunker.embedding_provider_id"
            )
        import pysbd

        language = str(config.get("language") or "en")
        percentile = float(config.get("breakpoint_percentile", 95))
        if not 0 < percentile <= 100:
            raise ValueError("breakpoint_percentile must be in (0, 100]")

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
            if len(sentences) == 1:
                s_text, s_start, s_end = sentences[0]
                pieces.append(make_piece(
                    segment, seg_idx, running_idx, s_text, s_start, s_end,
                ))
                running_idx += 1
                continue

            vectors = await embed_client.embed([s[0] for s in sentences])
            distances = [
                _cosine_distance(vectors[i], vectors[i + 1])
                for i in range(len(vectors) - 1)
            ]
            threshold = _percentile(distances, percentile)

            groups: list[list[tuple[str, int, int]]] = [[]]
            for i, sent in enumerate(sentences):
                groups[-1].append(sent)
                if i < len(distances) and distances[i] >= threshold:
                    groups.append([])

            for group in groups:
                if not group:
                    continue
                piece_text = " ".join(s[0] for s in group)
                pieces.append(make_piece(
                    segment, seg_idx, running_idx, piece_text,
                    group[0][1], group[-1][2],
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


def _cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 1.0
    return 1.0 - dot / (na * nb)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    # Linear interpolation between ranks.
    k = (len(s) - 1) * (pct / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


register("semantic", SemanticSplitter())
