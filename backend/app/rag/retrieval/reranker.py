"""Rerankers — re-score the top-N vector hits by relevance to the query.

Two backends:
  * :func:`rerank_hits` — LLM-as-judge, one prompt over all candidates.
  * :func:`cross_encoder_rerank_hits` — local sentence-transformers
    CrossEncoder. No network, no LLM cost; runs the model once per query.
"""

from __future__ import annotations

import asyncio
import json
import re
from threading import Lock
from typing import Any

from ...llm.base import LLMClient
from ..vector_store import ChunkHit

_SYSTEM = (
    "You are a relevance judge. Given a user query and a numbered list of "
    "candidate passages, score each passage from 0 to 10 for how directly "
    "it answers the query (10 = exact answer, 0 = irrelevant). Respond "
    "with ONLY a JSON array of objects like "
    '[{"id": 1, "score": 8}, {"id": 2, "score": 3}] — no prose, no '
    "code fences. Include every candidate exactly once."
)

_MAX_CHARS_PER_CHUNK = 1200


async def rerank_hits(
    client: LLMClient,
    query: str,
    hits: list[ChunkHit],
    top_n: int,
) -> list[ChunkHit]:
    if not hits or top_n <= 0:
        return hits[:top_n] if top_n > 0 else hits

    candidates = hits[: max(top_n * 3, top_n)]
    lines = [f"Query: {query}", "", "Passages:"]
    for idx, hit in enumerate(candidates, start=1):
        snippet = hit.content[:_MAX_CHARS_PER_CHUNK]
        lines.append(f"[{idx}] {snippet}")

    try:
        resp = await client.complete(
            [{"role": "user", "content": "\n".join(lines)}],
            system=_SYSTEM,
        )
    except Exception:
        return candidates[:top_n]

    scores = _parse_scores(resp.content or "", len(candidates))
    if not scores:
        return candidates[:top_n]

    ranked = sorted(
        enumerate(candidates),
        key=lambda pair: scores.get(pair[0] + 1, -1.0),
        reverse=True,
    )
    out: list[ChunkHit] = []
    for original_idx, hit in ranked[:top_n]:
        new_score = scores.get(original_idx + 1)
        if new_score is not None:
            hit = ChunkHit(
                chunk_id=hit.chunk_id,
                document_id=hit.document_id,
                content=hit.content,
                source_uri=hit.source_uri,
                section_title=hit.section_title,
                page_number=hit.page_number,
                score=new_score / 10.0,
            )
        out.append(hit)
    return out


def _parse_scores(text: str, n_candidates: int) -> dict[int, float]:
    text = text.strip()
    if not text:
        return {}
    # Strip markdown code fences if the model added them despite the instruction.
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if not match:
            return {}
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return {}
    out: dict[int, float] = {}
    if not isinstance(data, list):
        return {}
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            idx = int(item.get("id"))
            score = float(item.get("score"))
        except (TypeError, ValueError):
            continue
        if 1 <= idx <= n_candidates:
            out[idx] = score
    return out


# ---------------------------------------------------------------------------
# Local cross-encoder reranker
# ---------------------------------------------------------------------------

DEFAULT_CROSS_ENCODER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

# CrossEncoder load is expensive (downloads weights on first use, then loads
# them into RAM). Cache per model name across calls so a steady-stream of
# queries pays the cost exactly once.
_cross_encoder_cache: dict[str, Any] = {}
_cross_encoder_cache_lock = Lock()


def _get_cross_encoder(model_name: str) -> Any:
    cached = _cross_encoder_cache.get(model_name)
    if cached is not None:
        return cached
    with _cross_encoder_cache_lock:
        cached = _cross_encoder_cache.get(model_name)
        if cached is not None:
            return cached
        from sentence_transformers import CrossEncoder

        model = CrossEncoder(model_name)
        _cross_encoder_cache[model_name] = model
        return model


async def cross_encoder_rerank_hits(
    query: str,
    hits: list[ChunkHit],
    top_n: int,
    *,
    model_name: str = DEFAULT_CROSS_ENCODER_MODEL,
) -> list[ChunkHit]:
    """Rerank ``hits`` with a sentence-transformers CrossEncoder.

    The model produces a single relevance score per (query, passage) pair.
    Scores are normalised to [0, 1] via a sigmoid so they're comparable to
    vector-store cosine scores downstream.
    """

    if not hits or top_n <= 0:
        return hits[:top_n] if top_n > 0 else hits

    candidates = hits[: max(top_n * 3, top_n)]
    snippets = [(query, h.content[:_MAX_CHARS_PER_CHUNK]) for h in candidates]

    try:
        model = await asyncio.to_thread(_get_cross_encoder, model_name)
        raw_scores = await asyncio.to_thread(model.predict, snippets)
    except Exception:
        return candidates[:top_n]

    try:
        scores = [float(s) for s in raw_scores]
    except (TypeError, ValueError):
        return candidates[:top_n]

    ranked = sorted(
        enumerate(candidates),
        key=lambda pair: scores[pair[0]],
        reverse=True,
    )
    out: list[ChunkHit] = []
    for original_idx, hit in ranked[:top_n]:
        normalised = 1.0 / (1.0 + pow(2.718281828, -scores[original_idx]))
        out.append(
            ChunkHit(
                chunk_id=hit.chunk_id,
                document_id=hit.document_id,
                content=hit.content,
                source_uri=hit.source_uri,
                section_title=hit.section_title,
                page_number=hit.page_number,
                score=normalised,
            )
        )
    return out
