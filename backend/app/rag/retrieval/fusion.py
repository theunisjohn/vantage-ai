"""Reciprocal Rank Fusion (RRF) for combining ranked hit lists.

Used by the hybrid retrieval path to merge vector and BM25 results into a
single ordering without trying to normalize cosine and BM25 scores, which
are not directly comparable.
"""

from __future__ import annotations

from dataclasses import replace

from ..vector_store import ChunkHit


def rrf_fuse(
    result_lists: list[list[ChunkHit]],
    *,
    top_k: int,
    k: int = 60,
) -> list[ChunkHit]:
    """Fuse ranked hit lists by Reciprocal Rank Fusion.

    RRF score for a chunk = ``sum(1 / (k + rank_i))`` over every list that
    contains it (rank is 1-based). ``k`` dampens the tail; 60 is the value
    from the original paper (Cormack et al., 2009) and is a safe default.
    The returned hits carry the fused score in ``ChunkHit.score`` and keep
    the first-seen metadata (content / section / page / uri).
    """
    if not result_lists:
        return []

    fused_scores: dict = {}
    first_seen: dict = {}

    for hits in result_lists:
        for rank, hit in enumerate(hits, start=1):
            fused_scores[hit.chunk_id] = fused_scores.get(hit.chunk_id, 0.0) + 1.0 / (k + rank)
            first_seen.setdefault(hit.chunk_id, hit)

    ordered_ids = sorted(fused_scores, key=fused_scores.get, reverse=True)
    return [
        replace(first_seen[chunk_id], score=fused_scores[chunk_id])
        for chunk_id in ordered_ids[:top_k]
    ]
