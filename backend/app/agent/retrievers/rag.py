"""RAG retriever — pgvector + BM25 over chunks indexed by the ``rag`` consumer.

Multi-stage retrieval pipeline, each stage toggled via the latest workspace config snapshot in ``app.workspace_config``:

    user_query
      → (optional) query rewrite
      → (optional) query expansion + HyDE → extra query/doc vectors
      → vector_store.query (merged, deduped by chunk_id)
      → (optional) LLM reranker
      → top-k context block
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger

from ...llm.base import LLMClient
from ...llm.factory import build_completion_client, build_embedding_client
from ...orm.models.data import DataSource
from ...orm.models.ingestion import Ingestion
from ...orm.models.llm import EmbeddingProvider, LlmProvider
from ...orm.models.workspace import Workspace, WorkspaceLlmProvider
from ...rag import bm25_store, vector_store
from ...rag.retrieval import (
    cross_encoder_rerank_hits,
    expand_query,
    generate_hypothetical_document,
    rerank_hits,
    rewrite_query,
    rrf_fuse,
)
from ...rag.vector_store import ChunkHit
from .. import experiment_overrides
from ..extract import ExtractedSignals
from ..retriever import Contribution, RetrievalContext, Retriever, resolve_param

logger = get_logger("RAG/RETRIEVAL")


class RagRetriever(Retriever):
    kind = "rag"

    async def direct_query(
        self,
        db: AsyncSession,
        workspace: Workspace,
        data_source: DataSource,
        ingestion: Ingestion,
        user_query: str,
        signals: ExtractedSignals,
        ctx: RetrievalContext,
    ) -> Contribution:
        """Workflow-path RAG: same pipeline as :meth:`contribute` but with
        the per-turn LLM enhancements forced off.

        ``signals`` is unused — RAG embeds the raw query directly.
        """
        del signals
        # Canonical location: workspace_config.retrieval.rag.workflow_rag_enable_enhancements.
        # Fall back to the legacy top-level key for older workspaces.
        retrieval = (ctx.workspace_config.get("retrieval") or {})
        rag_block = retrieval.get("rag") if isinstance(retrieval, dict) else None
        if isinstance(rag_block, dict) and "workflow_rag_enable_enhancements" in rag_block:
            enabled = bool(rag_block.get("workflow_rag_enable_enhancements"))
        else:
            enabled = bool(
                ctx.workspace_config.get("workflow_rag_enable_enhancements", False)
            )
        force_off = not enabled
        if force_off:
            shadow_overrides = {
                kind: dict(params) for kind, params in ctx.overrides.items()
            }
            rag_overrides = shadow_overrides.setdefault("rag", {})
            rag_overrides["query_rewrite_enabled"] = False
            rag_overrides["query_expansion_count"] = 0
            rag_overrides["hyde_enabled"] = False
            rag_overrides["rerank_top_n"] = 0
            shadow_ctx = RetrievalContext(
                current_user=ctx.current_user,
                http_timeout=ctx.http_timeout,
                workspace_config=ctx.workspace_config,
                overrides=shadow_overrides,
            )
        else:
            shadow_ctx = ctx
        return await self.contribute(
            db, workspace, data_source, ingestion, user_query, shadow_ctx,
        )

    async def contribute(
        self,
        db: AsyncSession,
        workspace: Workspace,
        data_source: DataSource,
        ingestion: Ingestion,
        user_query: str,
        ctx: RetrievalContext,
    ) -> Contribution:
        query = (user_query or "").strip()
        if not query:
            return Contribution()

        http_timeout = ctx.http_timeout
        src_cfg = data_source.config or {}

        # Experiment ingestion variant (#2): when this trial re-ingested the
        # data source into a scratch collection, retrieval must read from that
        # collection instead of the live index. None on the normal path.
        scratch_collection = experiment_overrides.scratch_collection_for_data_source(
            ctx.workspace_config, str(data_source.id),
        )
        collection_filter: uuid.UUID | None = None
        if scratch_collection:
            try:
                collection_filter = uuid.UUID(scratch_collection)
            except (TypeError, ValueError):
                collection_filter = None
        # When scoped to a scratch collection, drop the data-source filter —
        # the collection already isolates this trial's documents.
        ds_filter = None if collection_filter is not None else [data_source.id]

        # Caller's max classification (cached in the JWT / api-user context)
        # drives row-level security on the chunk/document read. None → the
        # store defaults to UNCLASSIFIED (fail closed).
        classification = (ctx.current_user or {}).get("max_classification")
        # Group-granted collections gate the documents policy: no grants =
        # no rows (there is deliberately no 'no grants = everything' rule).
        # A trial's scratch collection is appended so experiment runs can
        # read their own sandbox — it isolates data the workspace already
        # uses, and is never reachable outside the override.
        allowed_collections = list((ctx.current_user or {}).get("collection_ids") or [])
        if collection_filter is not None:
            allowed_collections.append(str(collection_filter))

        top_k = int(resolve_param(ctx, self.kind, src_cfg, "top_k", 5))
        # Cosine-similarity floor for vector hits (0.0 = off). Only applied
        # to vector scores — BM25/RRF scales aren't comparable.
        try:
            min_similarity = float(
                resolve_param(ctx, self.kind, src_cfg, "min_similarity", 0.0) or 0.0
            )
        except (TypeError, ValueError):
            min_similarity = 0.0
        rewrite_enabled = bool(
            resolve_param(ctx, self.kind, src_cfg, "query_rewrite_enabled", False)
        )
        expansion_count = int(
            resolve_param(ctx, self.kind, src_cfg, "query_expansion_count", 0) or 0
        )
        hyde_enabled = bool(
            resolve_param(ctx, self.kind, src_cfg, "hyde_enabled", False)
        )
        rerank_top_n = int(
            resolve_param(ctx, self.kind, src_cfg, "rerank_top_n", 0) or 0
        )
        rerank_kind = resolve_param(ctx, self.kind, src_cfg, "rerank_kind", "llm")
        if rerank_kind not in ("llm", "cross_encoder"):
            rerank_kind = "llm"

        method = resolve_param(ctx, self.kind, src_cfg, "method", "vector")
        if method not in ("vector", "bm25", "hybrid"):
            method = "vector"
        rrf_k_fuse = int(resolve_param(ctx, self.kind, src_cfg, "rrf_k", 60))

        embedder = await _get_embedder(db, ingestion, timeout=http_timeout)
        if method in ("vector", "hybrid") and embedder is None:
            logger.log(
                f"rag retriever skipped ds={data_source.name} ingestion={ingestion.id}: "
                f"no embedding_provider_id on the rag ingestion"
            )
            if method == "vector":
                return Contribution(retrieval_mode=method)

        needs_llm_reranker = rerank_top_n > 0 and rerank_kind == "llm"
        chat_client: LLMClient | None = None
        if rewrite_enabled or expansion_count > 0 or hyde_enabled or needs_llm_reranker:
            chat_client = await _get_chat_client(db, workspace.id, timeout=http_timeout)

        effective_query = query
        if rewrite_enabled and chat_client is not None:
            effective_query = await rewrite_query(chat_client, query)

        query_variants: list[str] = [effective_query]
        if expansion_count > 0 and chat_client is not None:
            variants = await expand_query(chat_client, effective_query, expansion_count)
            query_variants.extend(variants)

        # Build the "enhanced query" record: the rewritten query plus any
        # expansion variants, but only when enhancement actually changed
        # something versus the raw user query. One line per variant keeps it
        # readable in the DB column / logs.
        enhanced_parts = [v for v in query_variants if v and v.strip() != query.strip()]
        enhanced_query = "\n".join(dict.fromkeys(enhanced_parts)) or None
        if enhanced_query:
            logger.log(
                f"query enhancement ds={data_source.name} raw={query!r} "
                f"rewritten={effective_query!r} variants={len(query_variants)}"
            )

        hypothetical: str | None = None
        if hyde_enabled and chat_client is not None and method in ("vector", "hybrid"):
            hypothetical = await generate_hypothetical_document(chat_client, effective_query)

        per_query_k = top_k if rerank_top_n <= 0 else max(top_k, rerank_top_n)

        vector_hits: list[ChunkHit] = []
        if method in ("vector", "hybrid") and embedder is not None:
            texts_to_embed = list(query_variants)
            if hypothetical:
                texts_to_embed.append(hypothetical)
            vectors = await embedder.embed(texts_to_embed)
            merged_v: dict = {}
            for vec in vectors or []:
                hits = await vector_store.query(
                    db,
                    embedding=vec,
                    k=per_query_k,
                    collection_id=collection_filter,
                    data_source_ids=ds_filter,
                    classification=classification,
                    allowed_collection_ids=allowed_collections,
                )
                for hit in hits:
                    if min_similarity > 0.0 and hit.score < min_similarity:
                        continue
                    existing = merged_v.get(hit.chunk_id)
                    if existing is None or hit.score > existing.score:
                        merged_v[hit.chunk_id] = hit
            vector_hits = sorted(merged_v.values(), key=lambda h: h.score, reverse=True)

        bm25_hits: list[ChunkHit] = []
        if method in ("bm25", "hybrid"):
            merged_b: dict = {}
            for q in query_variants:
                hits = await bm25_store.query(
                    db,
                    query_text=q,
                    k=per_query_k,
                    collection_id=collection_filter,
                    data_source_ids=ds_filter,
                    classification=classification,
                    allowed_collection_ids=allowed_collections,
                )
                for hit in hits:
                    existing = merged_b.get(hit.chunk_id)
                    if existing is None or hit.score > existing.score:
                        merged_b[hit.chunk_id] = hit
            bm25_hits = sorted(merged_b.values(), key=lambda h: h.score, reverse=True)

        if method == "vector":
            ordered = vector_hits
        elif method == "bm25":
            ordered = bm25_hits
        else:
            ordered = rrf_fuse(
                [vector_hits, bm25_hits], top_k=per_query_k, k=rrf_k_fuse,
            )

        logger.log(
            f"retrieval method={method} data_source={data_source.name} "
            f"vector_hits={len(vector_hits)} bm25_hits={len(bm25_hits)} "
            f"fused={len(ordered)} variants={len(query_variants)} hyde={hypothetical is not None}"
        )
        for h in vector_hits:
            logger.log(f"  vector chunk={h.chunk_id} score={h.score:.3f} src={h.source_uri}")
        for h in bm25_hits:
            logger.log(f"  bm25   chunk={h.chunk_id} score={h.score:.3f} src={h.source_uri}")

        trace: dict[str, list[dict]] = {
            "vector": [
                {"chunk_id": str(h.chunk_id), "score": float(h.score), "source_uri": h.source_uri}
                for h in vector_hits
            ],
            "bm25": [
                {"chunk_id": str(h.chunk_id), "score": float(h.score), "source_uri": h.source_uri}
                for h in bm25_hits
            ],
        }

        if not ordered:
            return Contribution(
                trace=trace, retrieval_mode=method, enhanced_query=enhanced_query,
            )

        if rerank_top_n > 0:
            if rerank_kind == "cross_encoder":
                ordered = await cross_encoder_rerank_hits(
                    effective_query, ordered, rerank_top_n,
                )
            elif chat_client is not None:
                ordered = await rerank_hits(
                    chat_client, effective_query, ordered, rerank_top_n,
                )

        final_hits: list[ChunkHit] = ordered[:top_k]
        if not final_hits:
            return Contribution(
                trace=trace, retrieval_mode=method, enhanced_query=enhanced_query,
            )

        lines = [f"## Context from '{data_source.name}'", ""]
        for idx, hit in enumerate(final_hits, start=1):
            parts = [f"[{idx}] ({hit.source_uri}, score={hit.score:.3f})"]
            if hit.section_title:
                parts.append(f"  section: {hit.section_title}")
            if hit.page_number is not None:
                parts.append(f"  page: {hit.page_number}")
            parts.append(hit.content)
            lines.append("\n".join(parts))
            lines.append("")
        block = "\n".join(lines).rstrip()
        return Contribution(
            context_block=block,
            trace=trace,
            retrieval_mode=method,
            enhanced_query=enhanced_query,
        )


async def _get_embedder(db: AsyncSession, ingestion: Ingestion, *, timeout: float):
    if ingestion.embedding_provider_id is None:
        logger.log(
            f"rag ingestion {ingestion.id} has no embedding_provider_id; skipping vector retrieval"
        )
        return None
    provider = (await db.execute(
        select(EmbeddingProvider).where(
            EmbeddingProvider.id == ingestion.embedding_provider_id,
        )
    )).scalar_one_or_none()
    if provider is None:
        logger.log(
            f"rag ingestion {ingestion.id} references missing embedding_provider "
            f"{ingestion.embedding_provider_id}"
        )
        return None
    logger.log(f"retrieval embedder ingestion={ingestion.id} provider={provider.name}")
    return build_embedding_client(provider, timeout=timeout)


async def _get_chat_client(
    db: AsyncSession, workspace_id, *, timeout: float,
) -> LLMClient | None:
    link = (await db.execute(
        select(WorkspaceLlmProvider).where(
            WorkspaceLlmProvider.workspace_id == workspace_id,
            WorkspaceLlmProvider.is_default.is_(True),
        )
    )).scalars().first()
    if link is None:
        link = (await db.execute(
            select(WorkspaceLlmProvider).where(
                WorkspaceLlmProvider.workspace_id == workspace_id,
            )
        )).scalars().first()
    if link is None:
        return None
    provider = (await db.execute(
        select(LlmProvider).where(LlmProvider.id == link.llm_provider_id)
    )).scalar_one_or_none()
    if provider is None:
        return None
    try:
        return build_completion_client(provider, timeout=timeout)
    except Exception:
        return None
