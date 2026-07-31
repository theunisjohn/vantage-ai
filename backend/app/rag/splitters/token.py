"""Token-window splitter.

Encode each segment with the provided tokenizer, slide a fixed-size window
with ``overlap`` tokens of preamble, decode each window back to text. The
tokenizer auto-binds to the data source's configured embedding provider
unless ``chunker.tokenizer_provider_id`` overrides it at the ingestion
layer. Character offsets are not meaningful here (tokens ↔ chars is
lossy), so they're omitted from piece metadata.
"""

from __future__ import annotations

from ...llm.base import EmbeddingClient
from ...llm.tokenizers import Tokenizer
from ..chunker import register
from ..metadata import ChunkPiece, Segment
from ._common import make_piece


class TokenSplitter:
    async def split(
        self,
        segments: list[Segment],
        *,
        config: dict,
        embed_client: EmbeddingClient | None = None,
        tokenizer: Tokenizer | None = None,
    ) -> list[ChunkPiece]:
        if tokenizer is None:
            raise ValueError(
                "token splitter requires a tokenizer; resolve one via "
                "llm.tokenizers.get_tokenizer_for(provider) before dispatching"
            )

        size = int(config.get("size", 512))
        overlap = int(config.get("overlap", 64))
        if size <= 0:
            raise ValueError("chunk size must be > 0")
        if overlap < 0 or overlap >= size:
            raise ValueError("overlap must be in [0, size)")

        pieces: list[ChunkPiece] = []
        running_idx = 0
        step = size - overlap

        for seg_idx, segment in enumerate(segments):
            text = (segment.text or "").strip()
            if not text:
                continue

            ids = tokenizer.encode(text)
            if not ids:
                continue

            start = 0
            while start < len(ids):
                end = min(start + size, len(ids))
                piece_text = tokenizer.decode(ids[start:end]).strip()
                if piece_text:
                    pieces.append(make_piece(
                        segment, seg_idx, running_idx, piece_text, None, None,
                    ))
                    running_idx += 1
                if end == len(ids):
                    break
                start += step

        return pieces


register("token", TokenSplitter())
