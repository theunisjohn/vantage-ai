from __future__ import annotations

import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.database import AsyncSessionLocal
from ..core.logger import get_logger
from ..graph.neo4j_client import get_neo4j_client
from ..orm.models.documents import Classification, Document
from ..orm.models.ingestion import Ingestion
from ..orm.repository import database as repo
from ..rag.cleaner import clean_text
from ..rag.ingestion import (
    FETCHERS,
    IngestItem,
    _drop_empty,
    _load_connector_config,
)
from ..rag.metadata import derive_metadata
from .extractors import select_extractor
from .logs import collect_fetch_events, log_step
from .types import PreparedDoc

logger = get_logger("INGEST/PREPARE")


async def prepare_data_source(
    data_source_id: uuid.UUID,
    *,
    ingestion: Ingestion,
    ingestion_config: dict | None = None,
    collection_id: uuid.UUID | None = None,
    classification: Classification = Classification.UNCLASSIFIED,
    max_items: int | None = None,
    collection_scoped_dedup: bool = False,
    same_run_document_ids: set[uuid.UUID] | None = None,
    ingestion_policy_override: str | None = None,
    run_id: uuid.UUID | None = None,
    pipeline_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
) -> list[PreparedDoc]:
    # Run identity bundled once and threaded to every log_step call below so
    # prepare-step rows share the run's run_id / pipeline_id / workspace_id.
    log_ctx = {
        "run_id": run_id,
        "pipeline_id": pipeline_id,
        "workspace_id": workspace_id,
    }
    async with AsyncSessionLocal() as db:
        prepared = await _run(
            db,
            data_source_id,
            ingestion=ingestion,
            ingestion_config=ingestion_config or {},
            collection_id=collection_id,
            classification=classification,
            max_items=max_items,
            collection_scoped_dedup=collection_scoped_dedup,
            same_run_document_ids=same_run_document_ids,
            ingestion_policy_override=ingestion_policy_override,
            log_ctx=log_ctx,
        )
        await db.commit()
        return prepared


async def _run(
    db: AsyncSession,
    data_source_id: uuid.UUID,
    *,
    ingestion: Ingestion,
    ingestion_config: dict,
    collection_id: uuid.UUID | None,
    classification: Classification,
    max_items: int | None = None,
    collection_scoped_dedup: bool = False,
    same_run_document_ids: set[uuid.UUID] | None = None,
    ingestion_policy_override: str | None = None,
    log_ctx: dict | None = None,
) -> list[PreparedDoc]:
    ds = await repo.get_data_source_by_id(db, data_source_id)
    if ds is None:
        raise ValueError(f"DataSource not found: {data_source_id}")
    connector = await repo.get_data_connector_by_id(db, ds.data_connector_id)
    if connector is None:
        raise ValueError(f"DataConnector not found: {ds.data_connector_id}")

    fetcher = FETCHERS.get(connector.vendor)
    if fetcher is None:
        raise ValueError(f"No ingestion fetcher registered for vendor '{connector.vendor}'")

    ingestion_policy = ingestion_policy_override or ingestion.ingestion_policy or "skip"
    # ``clean_text.enabled`` lives on the per-pipeline IngestionConfig now —
    # set in the Pipeline modal on the canvas. Per-data-source clean_text on
    # DataSource.config is deprecated; fall back to it only for legacy rows
    # so existing installs keep working until users re-save the pipeline.
    cfg_clean = (ingestion_config.get("clean_text") or {}) if ingestion_config else {}
    if "enabled" in cfg_clean:
        clean_enabled = bool(cfg_clean.get("enabled", True))
    else:
        legacy = ((ds.config or {}).get("clean_text") or {})
        clean_enabled = bool(legacy.get("enabled", True))
    connector_cfg = _load_connector_config(connector)

    extractor = select_extractor(
        kind=ingestion.kind,
        share_prepared_docs=bool(ingestion.share_prepared_docs),
    )

    logger.log(
        f"prepare start: data_source={data_source_id} vendor={connector.vendor} "
        f"policy={ingestion_policy} clean={clean_enabled} extractor={extractor.name} "
        f"kind={ingestion.kind} share_prepared_docs={ingestion.share_prepared_docs}"
    )

    # Capture fetch-phase activity (source access, listing, downloads, per-file
    # decisions, failures) the fetcher emits, then persist each as an
    # ingestion_log row so the run timeline shows what happened before any
    # document existed. The fetch step is logged with the data source's name
    # for context; rows carry the run identity in log_ctx but no document_id.
    log_ctx = log_ctx or {}
    with collect_fetch_events() as fetch_events:
        items = [item async for item in fetcher(ds, connector, connector_cfg, extractor)]
    logger.log(f"fetched {len(items)} item(s)")

    for ev in fetch_events:
        await log_step(
            db,
            pipeline="fetch",
            document_id=None,
            step=ev.step,
            status=ev.status,
            message=ev.message,
            error_message=ev.message if ev.status == "error" else None,
            **log_ctx,
        )

    # Bounded subset for experiment ingestion variants: take a deterministic
    # slice so every trial re-chunks the SAME documents (sorted by source_uri
    # for stability), only the chunking config differs. ``max_items`` is None
    # on the normal ingestion path (process everything).
    if max_items is not None and max_items >= 0 and len(items) > max_items:
        items = sorted(items, key=lambda it: getattr(it, "source_uri", "") or "")[:max_items]
        logger.log(f"bounded to {len(items)} item(s) for experiment variant")

    prepared: list[PreparedDoc] = []
    for item in items:
        result = await _prepare_one(
            db,
            item,
            data_source_id=data_source_id,
            collection_id=collection_id,
            classification=classification,
            ingestion_policy=ingestion_policy,
            clean_enabled=clean_enabled,
            collection_scoped_dedup=collection_scoped_dedup,
            same_run_document_ids=same_run_document_ids,
            log_ctx=log_ctx or {},
        )
        if result is not None:
            prepared.append(result)

    logger.log(f"prepare done: data_source={data_source_id} prepared={len(prepared)}")
    return prepared


async def _prepare_one(
    db: AsyncSession,
    item: IngestItem,
    *,
    data_source_id: uuid.UUID,
    collection_id: uuid.UUID | None,
    classification: Classification,
    ingestion_policy: str,
    clean_enabled: bool,
    collection_scoped_dedup: bool = False,
    same_run_document_ids: set[uuid.UUID] | None = None,
    log_ctx: dict | None = None,
) -> PreparedDoc | None:
    log_ctx = log_ctx or {}
    same_run_ids = same_run_document_ids or set()
    t0 = time.monotonic()

    if clean_enabled:
        for seg in item.extract_result.segments:
            seg.text = clean_text(seg.text, doc_type=item.doc_type)

    full_text = item.extract_result.full_text
    if not full_text.strip():
        logger.log(f"skipped (empty): uri={item.source_uri}")
        return None

    existing = await repo.list_documents_by_source_uri(
        db, source_uri=item.source_uri, data_source_id=data_source_id,
        collection_id=collection_id, collection_scoped=collection_scoped_dedup,
    )
    identical_ids = [doc_id for doc_id, src_hash in existing if src_hash == item.source_hash]
    stale_ids = [doc_id for doc_id, src_hash in existing if src_hash != item.source_hash]

    # Documents registered earlier in THIS run by a sibling pipeline (RAG runs
    # before graph in combo mode) must be reused, never deleted — a 'reingest'
    # policy on the second pipeline would otherwise wipe the first pipeline's
    # chunks/embeddings via delete_documents_with_chunks.
    same_run_identical = [doc_id for doc_id in identical_ids if doc_id in same_run_ids]

    if identical_ids and (ingestion_policy == "skip" or same_run_identical):
        doc_id = same_run_identical[0] if same_run_identical else identical_ids[0]
        existing_doc = await _load_document(db, doc_id)
        if existing_doc is None:
            return None
        reason = "same-run sibling" if same_run_identical else "hash match"
        logger.log(f"reusing existing doc={doc_id} uri={item.source_uri} ({reason})")
        await log_step(
            db,
            pipeline="prepare",
            document_id=doc_id,
            step="skip_same_run" if same_run_identical else "skip_hash_match",
            status="success",
            duration_ms=int((time.monotonic() - t0) * 1000),
            **log_ctx,
        )
        return PreparedDoc(
            document_id=doc_id,
            data_source_id=data_source_id,
            source_uri=item.source_uri,
            source_hash=item.source_hash,
            doc_type=item.doc_type,
            original_filename=item.original_filename,
            classification=existing_doc.classification,
            extract_result=item.extract_result,
            full_text=full_text,
            source_metadata=item.source_metadata,
            is_new=False,
        )

    to_delete = stale_ids + (identical_ids if ingestion_policy == "reingest" else [])
    to_delete = [doc_id for doc_id in to_delete if doc_id not in same_run_ids]
    if to_delete:
        logger.log(f"replacing {len(to_delete)} prior document(s) for uri={item.source_uri}")
        await repo.delete_documents_with_chunks(db, to_delete)
        # Mirror the relational delete in Neo4j (assertions, mentions,
        # orphaned entities) so graph re-ingests rebuild instead of
        # accumulating. Best-effort: rag-only sources have no graph
        # footprint, and a purge failure must not abort ingestion.
        try:
            graph_client = await get_neo4j_client()
            await graph_client.delete_documents(to_delete)
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"graph purge failed for {len(to_delete)} replaced doc(s) "
                f"of uri={item.source_uri}: {exc!r}",
                level="warning",
            )

    derived = derive_metadata(full_text)
    doc_metadata = _drop_empty({
        "source": item.source_metadata,
        "content": item.extract_result.metadata,
        "derived": derived,
    })

    doc_id = uuid.uuid4()
    doc = Document(
        id=doc_id,
        collection=collection_id,
        data_source_id=data_source_id,
        source_uri=item.source_uri,
        source_hash=item.source_hash,
        doc_type=item.doc_type,
        original_filename=item.original_filename,
        status="prepared",
        classification=classification,
        version=1,
        metadata_=doc_metadata or None,
    )
    db.add(doc)
    await db.flush()

    await log_step(
        db,
        pipeline="prepare",
        document_id=doc.id,
        step="register",
        status="success",
        duration_ms=int((time.monotonic() - t0) * 1000),
        **log_ctx,
    )

    return PreparedDoc(
        document_id=doc.id,
        data_source_id=data_source_id,
        source_uri=item.source_uri,
        source_hash=item.source_hash,
        doc_type=item.doc_type,
        original_filename=item.original_filename,
        classification=classification,
        extract_result=item.extract_result,
        full_text=full_text,
        source_metadata=item.source_metadata,
        is_new=True,
    )


async def _load_document(db: AsyncSession, doc_id: uuid.UUID) -> Document | None:
    from sqlalchemy import select

    result = await db.execute(select(Document).where(Document.id == doc_id))
    return result.scalar_one_or_none()
