"""Graph consumer — extract entities + relations for PreparedDocs.

Registered as pipeline ``"graph"``. Receives already-prepared documents
and runs the graph-specific stages: LLM extraction, batch normalization,
and Neo4j writes. Document identity is taken from PreparedDoc.document_id
so the :Document nodes always match Postgres rows 1:1.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

from ..core.config import get_settings
from ..core.database import AsyncSessionLocal
from ..core.logger import get_logger
from ..ingestion import registry as ingestion_registry
from ..ingestion.logs import log_step
from ..ingestion.types import PreparedDoc
from ..llm.factory import build_completion_client
from ..orm.models.documents import Document
from ..orm.models.ingestion import Ingestion
from ..orm.repository import database as repo
from ..rag.ingestion import resolve_embedder
from .extractor import ExtractionResult, Relation, extract_entities_and_relations
from .neo4j_client import get_neo4j_client
from .normalizer import CanonicalEntity, NormalizationMap, normalize_entities

logger = get_logger("GRAPH/CONSUMER")


async def extract_and_write_graph(
    prepared: list[PreparedDoc],
    ctx: dict[str, Any],
) -> dict[str, Any]:
    if not prepared:
        return {"documents_processed": 0, "entities_upserted": 0, "assertions_upserted": 0}

    settings = get_settings()

    ingestion: Ingestion = ctx["ingestion"]
    if ingestion.llm_provider_id is None:
        raise ValueError(
            f"graph pipeline requires Ingestion.llm_provider_id "
            f"(ingestion={ingestion.id})"
        )
    llm_provider_id: uuid.UUID = ingestion.llm_provider_id
    ingestion_config: dict[str, Any] = ctx.get("ingestion_config") or {}
    # Collection scope for the security layer — stamped on Document and
    # Assertion nodes alongside data_source_id + classification so graph
    # reads can filter by collection. May be None (no collection configured).
    collection_id_raw = ctx.get("collection_id")
    collection_id: uuid.UUID | None = (
        collection_id_raw
        if isinstance(collection_id_raw, uuid.UUID)
        else uuid.UUID(str(collection_id_raw))
        if collection_id_raw
        else None
    )
    entity_types = (
        ingestion_config.get("entity_types") or settings.graph_entity_types
    )
    relation_types = (
        ingestion_config.get("relation_types") or settings.graph_relation_types
    )

    async with AsyncSessionLocal() as db:
        llm_provider = await repo.get_llm_provider_by_id(db, llm_provider_id)
        if llm_provider is None:
            raise ValueError(f"LlmProvider {llm_provider_id} not found")
        llm_client = build_completion_client(
            llm_provider, timeout=settings.agent_http_timeout,
        )

        try:
            embed_client, _embed_id = await resolve_embedder(db, ingestion.id)
        except ValueError as exc:
            logger.log(f"No embedder available ({exc}); skipping cosine normalization")
            embed_client = None

    skip_already_built = (ingestion.ingestion_policy or "skip") == "skip"
    already_built_ids: set[uuid.UUID] = set()
    if skip_already_built:
        async with AsyncSessionLocal() as db:
            already_built_ids = await _load_graph_built_doc_ids(
                db, [p.document_id for p in prepared],
            )

    extractions: list[tuple[PreparedDoc, ExtractionResult]] = []
    failed: list[str] = []
    skipped = 0
    for p in prepared:
        if p.document_id in already_built_ids:
            logger.log(
                f"graph: doc={p.document_id} already graph_built; skipping (policy=skip)"
            )
            skipped += 1
            continue
        try:
            text = p.full_text
            if not text.strip():
                failed.append(p.source_uri)
                continue
            t0 = time.monotonic()
            extraction = await extract_entities_and_relations(
                text,
                llm_client,
                entity_types=entity_types,
                relation_types=relation_types,
                max_chars_per_window=settings.graph_llm_max_chars_per_window,
            )
            extractions.append((p, extraction))
            await _log(
                p.document_id,
                step="extract_entities",
                status="success",
                duration_ms=int((time.monotonic() - t0) * 1000),
            )
        except Exception as exc:  # noqa: BLE001
            logger.log(f"extract failed for {p.source_uri}: {exc!r}")
            failed.append(p.source_uri)
            await _log(
                p.document_id,
                step="extract_entities",
                status="error",
                error_message=str(exc),
            )

    if not extractions:
        return {
            "documents_processed": 0,
            "entities_upserted": 0,
            "assertions_upserted": 0,
            "skipped": skipped,
            "failed_files": failed,
        }

    all_entities = [e for _, ext in extractions for e in ext.entities]
    t0 = time.monotonic()
    norm = await normalize_entities(
        all_entities,
        embed_client=embed_client,
        fuzz_threshold=settings.graph_fuzz_threshold,
        cosine_threshold=settings.graph_cosine_threshold,
    )
    normalize_ms = int((time.monotonic() - t0) * 1000)
    for p, _ in extractions:
        await _log(p.document_id, step="normalize", status="success",
                   duration_ms=normalize_ms)

    canonicals, resolved_relations = _apply_normalization(extractions, norm)

    entity_mentions: dict[str, list[tuple[uuid.UUID, float]]] = {}
    for p, ext in extractions:
        for e in ext.entities:
            canon = norm.resolve(e.text, e.type)
            if canon is None:
                continue
            entity_mentions.setdefault(canon.id, []).append((p.document_id, 1.0))

    client = await get_neo4j_client()

    for p, _ in extractions:
        await client.upsert_document(
            doc_id=p.document_id,
            source_uri=p.source_uri,
            data_source_id=p.data_source_id,
            doc_type=p.doc_type,
            classification=p.classification,
            collection_id=collection_id,
        )

    entities_upserted = 0
    for canon_id, canon in canonicals.items():
        await client.upsert_entity(
            canonical_id=canon_id,
            canonical_name=canon.canonical_name,
            type_=canon.type,
            aliases=canon.aliases,
        )
        entities_upserted += 1

    for canon_id, mentions in entity_mentions.items():
        seen_docs: set[uuid.UUID] = set()
        for doc_id, confidence in mentions:
            if doc_id in seen_docs:
                continue
            seen_docs.add(doc_id)
            await client.upsert_mention(
                entity_canonical_id=canon_id,
                document_id=doc_id,
                confidence=confidence,
            )

    assertions_upserted = 0
    for p, relation, head, tail in resolved_relations:
        await client.upsert_assertion(
            head_id=head.id,
            tail_id=tail.id,
            predicate=relation.label,
            source_document_id=p.document_id,
            confidence=relation.confidence,
            classification=p.classification,
            collection_id=collection_id,
        )
        assertions_upserted += 1

    # Mark each processed Document as graph_built.
    async with AsyncSessionLocal() as db:
        for p, _ in extractions:
            doc = await _load_document(db, p.document_id)
            if doc is not None and doc.status in {"prepared", "rag_indexed"}:
                doc.status = "graph_built"
            await _log(
                p.document_id,
                step="write_graph",
                status="success",
                db=db,
            )
        await db.commit()

    return {
        "documents_processed": len(extractions),
        "entities_upserted": entities_upserted,
        "assertions_upserted": assertions_upserted,
        "skipped": skipped,
        "failed_files": failed,
    }


def _apply_normalization(
    extractions: list[tuple[PreparedDoc, ExtractionResult]],
    norm: NormalizationMap,
) -> tuple[dict[str, CanonicalEntity], list[tuple[PreparedDoc, Relation, CanonicalEntity, CanonicalEntity]]]:
    canonicals: dict[str, CanonicalEntity] = {}
    resolved: list[tuple[PreparedDoc, Relation, CanonicalEntity, CanonicalEntity]] = []
    for p, ext in extractions:
        for e in ext.entities:
            canon = norm.resolve(e.text, e.type)
            if canon is not None:
                canonicals[canon.id] = canon
        for r in ext.relations:
            head = norm.resolve(r.head, _guess_type(r.head, ext)) or _first_canon(norm, r.head)
            tail = norm.resolve(r.tail, _guess_type(r.tail, ext)) or _first_canon(norm, r.tail)
            if head is None or tail is None:
                continue
            canonicals[head.id] = head
            canonicals[tail.id] = tail
            resolved.append((p, r, head, tail))
    return canonicals, resolved


def _guess_type(text: str, extraction: ExtractionResult) -> str:
    for e in extraction.entities:
        if e.text == text:
            return e.type
    return ""


def _first_canon(norm: NormalizationMap, text: str) -> CanonicalEntity | None:
    lowered = text.lower()
    for (alias_lower, _type), canon in norm.entries.items():
        if alias_lower == lowered:
            return canon
    return None


async def _load_document(db, doc_id: uuid.UUID) -> Document | None:
    from sqlalchemy import select

    result = await db.execute(select(Document).where(Document.id == doc_id))
    return result.scalar_one_or_none()


async def _load_graph_built_doc_ids(
    db, doc_ids: list[uuid.UUID],
) -> set[uuid.UUID]:
    """Return the subset of ``doc_ids`` whose Document.status == 'graph_built'.

    Used by the graph consumer to honour the 'skip' ingestion policy:
    if a Document has already been built into the graph, don't re-run
    the LLM extraction or re-write Neo4j entities for it.
    """
    if not doc_ids:
        return set()
    from sqlalchemy import select

    rows = (await db.execute(
        select(Document.id).where(
            Document.id.in_(doc_ids),
            Document.status == "graph_built",
        )
    )).all()
    return {row[0] for row in rows}


async def _log(
    doc_id: uuid.UUID,
    *,
    step: str,
    status: str,
    duration_ms: int | None = None,
    error_message: str | None = None,
    db=None,
) -> None:
    if db is not None:
        await log_step(
            db,
            pipeline="graph",
            document_id=doc_id,
            step=step,
            status=status,
            duration_ms=duration_ms,
            error_message=error_message,
        )
        return
    async with AsyncSessionLocal() as session:
        await log_step(
            session,
            pipeline="graph",
            document_id=doc_id,
            step=step,
            status=status,
            duration_ms=duration_ms,
            error_message=error_message,
        )
        await session.commit()


# Register on import.
ingestion_registry.register("graph", extract_and_write_graph)
