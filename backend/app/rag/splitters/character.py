"""Fixed-size character-window splitter — the current default behavior."""

from __future__ import annotations

from ...llm.base import EmbeddingClient
from ...llm.tokenizers import Tokenizer
from ..chunker import register
from ..metadata import ChunkPiece, Segment
from ._common import make_piece


class CharacterSplitter:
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
        if size <= 0:
            raise ValueError("chunk size must be > 0")
        if overlap < 0 or overlap >= size:
            raise ValueError("overlap must be in [0, size)")

        pieces: list[ChunkPiece] = []
        step = size - overlap
        running_idx = 0

        for seg_idx, segment in enumerate(segments):
            text = (segment.text or "").strip()
            if not text:
                continue

            if len(text) <= size:
                pieces.append(make_piece(segment, seg_idx, running_idx, text, 0, len(text)))
                running_idx += 1
                continue

            start = 0
            while start < len(text):
                end = min(start + size, len(text))
                pieces.append(make_piece(
                    segment, seg_idx, running_idx, text[start:end], start, end,
                ))
                running_idx += 1
                if end == len(text):
                    break
                start += step

        return pieces


register("character", CharacterSplitter())
