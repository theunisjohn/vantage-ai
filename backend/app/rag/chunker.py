"""Chunking dispatcher.

Holds a registry of splitter implementations keyed by strategy name. Each
splitter module under ``splitters/`` self-registers at import time, so
``from app.rag import splitters`` populates the ``SPLITTERS`` dict. The
``chunk`` entry point picks one by ``config["strategy"]`` and awaits it —
sync strategies return a ready list, semantic awaits an embed call.

Chunks still never straddle segment boundaries; that's a per-splitter
guarantee, kept so extractor-tagged page/section metadata propagates
cleanly onto every chunk.
"""

from __future__ import annotations

from typing import Protocol

from ..llm.base import EmbeddingClient
from ..llm.tokenizers import Tokenizer
from .metadata import ChunkPiece, Segment


class Splitter(Protocol):
    async def split(
        self,
        segments: list[Segment],
        *,
        config: dict,
        embed_client: EmbeddingClient | None = None,
        tokenizer: Tokenizer | None = None,
    ) -> list[ChunkPiece]: ...


SPLITTERS: dict[str, Splitter] = {}


def register(name: str, splitter: Splitter) -> None:
    SPLITTERS[name] = splitter


async def chunk(
    segments: list[Segment],
    *,
    config: dict,
    embed_client: EmbeddingClient | None = None,
    tokenizer: Tokenizer | None = None,
) -> list[ChunkPiece]:
    name = config.get("strategy", "character")
    splitter = SPLITTERS.get(name)
    if splitter is None:
        raise ValueError(
            f"Unknown chunker strategy '{name}'. Available: {sorted(SPLITTERS)}"
        )
    return await splitter.split(
        segments, config=config, embed_client=embed_client, tokenizer=tokenizer,
    )
