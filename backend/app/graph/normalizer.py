from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field

from ..core.logger import get_logger
from ..llm.base import EmbeddingClient
from .extractor import Entity

logger = get_logger("GRAPH/NORMALIZER")


def canonicalize(text: str) -> str:
    return " ".join(text.strip().lower().split())


def canonical_id_for(name: str, type_: str) -> str:
    payload = f"{canonicalize(name)}|{type_.upper()}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


@dataclass
class CanonicalEntity:
    id: str
    canonical_name: str
    type: str
    aliases: list[str] = field(default_factory=list)


@dataclass
class NormalizationMap:
    # Keyed by (original_text_lowercased, type) — the same string with a
    # different type is a different entity.
    entries: dict[tuple[str, str], CanonicalEntity] = field(default_factory=dict)

    def resolve(self, text: str, type_: str) -> CanonicalEntity | None:
        return self.entries.get((text.lower(), type_.upper()))


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        # path compression
        while self.parent[x] != root:
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


async def normalize_entities(
    entities: list[Entity],
    *,
    embed_client: EmbeddingClient | None = None,
    fuzz_threshold: int = 90,
    cosine_threshold: float = 0.92,
) -> NormalizationMap:
    if not entities:
        return NormalizationMap()

    # Group by type first — we never merge across types.
    by_type: dict[str, list[Entity]] = {}
    for e in entities:
        by_type.setdefault(e.type.upper(), []).append(e)

    out = NormalizationMap()
    for type_, group in by_type.items():
        await _normalize_group(
            type_=type_,
            group=group,
            out=out,
            embed_client=embed_client,
            fuzz_threshold=fuzz_threshold,
            cosine_threshold=cosine_threshold,
        )
    return out


async def _normalize_group(
    *,
    type_: str,
    group: list[Entity],
    out: NormalizationMap,
    embed_client: EmbeddingClient | None,
    fuzz_threshold: int,
    cosine_threshold: float,
) -> None:
    # Deduplicate by canonical form first.
    canonical_to_aliases: dict[str, list[str]] = {}
    canonical_order: list[str] = []
    for e in group:
        canon = canonicalize(e.text)
        if canon not in canonical_to_aliases:
            canonical_to_aliases[canon] = []
            canonical_order.append(canon)
        if e.text not in canonical_to_aliases[canon]:
            canonical_to_aliases[canon].append(e.text)

    canon_list = canonical_order
    n = len(canon_list)
    uf = _UnionFind(n)

    # Fuzzy merge.
    try:
        from rapidfuzz import fuzz, process
    except ImportError:
        logger.log("rapidfuzz not installed; skipping fuzzy normalization")
        fuzz = process = None  # type: ignore[assignment]

    if fuzz is not None and n > 1:
        scores = process.cdist(canon_list, canon_list, scorer=fuzz.token_set_ratio)
        for i in range(n):
            for j in range(i + 1, n):
                if scores[i][j] >= fuzz_threshold:
                    uf.union(i, j)

    # Collect fuzzy clusters.
    clusters: dict[int, list[int]] = {}
    for i in range(n):
        clusters.setdefault(uf.find(i), []).append(i)

    # Optional embedding-cosine second pass across cluster representatives.
    if embed_client is not None and len(clusters) > 1:
        reps = [canon_list[members[0]] for members in clusters.values()]
        cluster_roots = list(clusters.keys())
        try:
            vectors = await embed_client.embed(reps)
            for i in range(len(reps)):
                for j in range(i + 1, len(reps)):
                    if _cosine(vectors[i], vectors[j]) >= cosine_threshold:
                        uf.union(cluster_roots[i], cluster_roots[j])
        except Exception as exc:  # noqa: BLE001
            logger.log(f"Embedding merge failed, continuing with fuzzy clusters only: {exc!r}")

    # Rebuild clusters after potential cosine-driven unions.
    final_clusters: dict[int, list[int]] = {}
    for i in range(n):
        final_clusters.setdefault(uf.find(i), []).append(i)

    for members in final_clusters.values():
        # Choose the longest canonical form as the canonical name — it's
        # usually the most specific ("new york city" over "nyc").
        canonical_forms = [canon_list[m] for m in members]
        canonical_name = max(canonical_forms, key=len)
        aliases: list[str] = []
        for m in members:
            for alias in canonical_to_aliases[canon_list[m]]:
                if alias not in aliases:
                    aliases.append(alias)
        cid = canonical_id_for(canonical_name, type_)
        cluster_entity = CanonicalEntity(
            id=cid,
            canonical_name=canonical_name,
            type=type_,
            aliases=aliases,
        )
        for alias in aliases:
            out.entries[(alias.lower(), type_)] = cluster_entity
