"""RAG consumer — chunk, embed, and store vectors for PreparedDocs.

Registered as pipeline ``"rag"``. Receives already-prepared documents
(Postgres Document rows exist and classification/workspace scope is set)
and runs the RAG-specific stages: chunk the extract segments, embed the
pieces, and write to pgvector.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import AsyncSessionLocal
from ..core.logger import get_logger
from ..ingestion import registry as ingestion_registry
from ..ingestion.logs import log_step
from ..ingestion.types import PreparedDoc
from ..orm.models.documents import Chunk, Document
from ..orm.models.ingestion import Ingestion
from . import vector_store
from .chunker import chunk as chunk_segments
from .ingestion import (
    _resolve_chunker,
    _resolved_chunker_config,
    resolve_embedder,
)

logger = get_logger("RAG/CONSUMER")


async def rag_index_items(
    prepared: list[PreparedDoc],
    ctx: dict[str, Any],
) -> dict[str, Any]:
    if not prepared:
        return {"documents_indexed": 0, "chunks_indexed": 0}

    ingestion: Ingestion = ctx["ingestion"]
    data_source_id = prepared[0].data_source_id
    stats = {"documents_indexed": 0, "chunks_indexed": 0, "skipped": 0}

    ingestion_config: dict[str, Any] = ctx.get("ingestion_config") or {}

    # Run identity for the log rows; shared by every step of this run.
    log_ctx = {
        "run_id": ctx.get("run_id"),
        "pipeline_id": ctx.get("pipeline_id"),
        "workspace_id": ctx.get("workspace_id"),
    }

    async with AsyncSessionLocal() as db:
        embed_client, embed_provider_id = await resolve_embedder(db, ingestion.id)
        chunker_cfg, chunk_embed_client, chunk_embedder_id, tokenizer, tokenizer_provider_id = (
            await _resolve_chunker(db, ingestion_config, embed_client, embed_provider_id)
        )
        logger.log(
            f"rag consumer start: data_source={data_source_id} ingestion={ingestion.id} "
            f"strategy={chunker_cfg.get('strategy')} docs={len(prepared)}"
        )

        for p in prepared:
            try:
                await _index_one(
                    db,
                    p,
                    chunker_cfg=chunker_cfg,
                    chunk_embed_client=chunk_embed_client,
                    chunk_embedder_id=chunk_embedder_id,
                    tokenizer=tokenizer,
                    tokenizer_provider_id=tokenizer_provider_id,
                    embed_client=embed_client,
                    embed_provider_id=embed_provider_id,
                    stats=stats,
                    log_ctx=log_ctx,
                )
                await db.commit()
            except Exception as exc:  # noqa: BLE001
                # Surface the failure on the document instead of silently
                # aborting the batch (which previously made ingestion look
                # like it "stopped at prepare"). Roll back the partial write,
                # then log a failed step on its own transaction so it shows in
                # the ingestion log / Prefect trace.
                await db.rollback()
                logger.log(f"rag: indexing failed for doc={p.document_id}: {exc!r}")
                await log_step(
                    db, pipeline="rag", document_id=p.document_id, step="index",
                    status="error", error_message=str(exc),
                    embedding_provider_id=embed_provider_id, **log_ctx,
                )
                await db.commit()
                stats["failed"] = stats.get("failed", 0) + 1

    logger.log(
        f"rag consumer done: data_source={data_source_id} "
        f"indexed={stats['documents_indexed']} chunks={stats['chunks_indexed']}"
    )
    return stats


async def _index_one(
    db: AsyncSession,
    p: PreparedDoc,
    *,
    chunker_cfg: dict,
    chunk_embed_client,
    chunk_embedder_id: uuid.UUID | None,
    tokenizer,
    tokenizer_provider_id: uuid.UUID | None,
    embed_client,
    embed_provider_id: uuid.UUID | None,
    stats: dict[str, int],
    log_ctx: dict,
) -> None:
    doc = await _load_document(db, p.document_id)
    if doc is None:
        logger.log(f"rag: doc {p.document_id} missing; skipping")
        stats["skipped"] += 1
        return

    # Skip-hash-match path from prepare: the Document already exists with
    # the same source_hash, so chunks/embeddings already exist for it.
    # Re-chunking would append duplicates. Honour the 'skip' policy here.
    if not p.is_new:
        logger.log(
            f"rag: doc={p.document_id} already indexed (hash match); skipping"
        )
        stats["skipped"] += 1
        return

    doc.status = "processing"

    # Augment metadata with the resolved chunker config (reflecting the
    # actual strategy used for this run; keeps RAG traceability).
    existing_metadata = dict(doc.metadata_ or {})
    derived = dict(existing_metadata.get("derived") or {})
    derived["chunker_config"] = _resolved_chunker_config(
        chunker_cfg, chunk_embedder_id, tokenizer_provider_id,
    )
    existing_metadata["derived"] = derived
    doc.metadata_ = existing_metadata

    t1 = time.monotonic()
    pieces = await chunk_segments(
        p.extract_result.segments,
        config=chunker_cfg,
        embed_client=chunk_embed_client,
        tokenizer=tokenizer,
    )
    if not pieces:
        logger.log(f"no chunks produced for doc={p.document_id}; marking indexed")
        doc.status = "rag_indexed"
        return
    chunk_ms = int((time.monotonic() - t1) * 1000)
    await log_step(
        db, pipeline="rag", document_id=p.document_id, step="chunk",
        status="success", duration_ms=chunk_ms,
        num_chunks=len(pieces), **log_ctx,
    )

    t2 = time.monotonic()
    vectors = await embed_client.embed([piece.text for piece in pieces])
    embed_ms = int((time.monotonic() - t2) * 1000)
    await log_step(
        db, pipeline="rag", document_id=p.document_id, step="embed",
        status="success", duration_ms=embed_ms,
        embedding_provider_id=embed_provider_id, **log_ctx,
    )

    embed_rows: list[tuple[uuid.UUID, list[float]]] = []
    for piece, vec in zip(pieces, vectors):
        chunk = Chunk(
            document_id=p.document_id,
            data_source_id=p.data_source_id,
            chunk_index=piece.chunk_index,
            content=piece.text,
            section_title=piece.section_title,
            page_number=piece.page_number,
            classification=p.classification,
            metadata_=piece.metadata or None,
        )
        db.add(chunk)
        await db.flush()
        embed_rows.append((chunk.id, list(vec)))

    t3 = time.monotonic()
    await vector_store.store_embeddings_batch(db, rows=embed_rows)
    store_ms = int((time.monotonic() - t3) * 1000)
    await log_step(
        db, pipeline="rag", document_id=p.document_id, step="store_vectors",
        status="success", duration_ms=store_ms, **log_ctx,
    )

    doc.status = "rag_indexed"
    stats["documents_indexed"] += 1
    stats["chunks_indexed"] += len(pieces)


async def _load_document(db: AsyncSession, doc_id: uuid.UUID) -> Document | None:
    result = await db.execute(select(Document).where(Document.id == doc_id))
    return result.scalar_one_or_none()


# Register on import.
ingestion_registry.register("rag", rag_index_items)
