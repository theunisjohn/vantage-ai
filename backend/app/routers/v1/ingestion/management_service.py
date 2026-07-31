import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ....orm.models.data import DataSource
from ....orm.models.ingestion import Ingestion
from ....orm.models.llm import EmbeddingProvider, LlmProvider
from ....orm.repository import database as repo
from ....orm.pydantic.ingestion import IngestionKind, IngestionPolicy, IngestionResponse
from ....ingestion.runtime_config import normalize_runtime_config, supports_runtime_config

_VALID_INGESTION_POLICIES: set[str] = {"reingest", "skip"}
_VALID_KINDS: set[str] = {"rag", "graph", "tabular"}


def _build_response(
    row: Ingestion,
    config: dict[str, Any],
    *,
    warning: str | None = None,
) -> IngestionResponse:
    """Hydrate an ``IngestionResponse`` from an ``Ingestion`` row plus its
    latest ``IngestionConfig`` payload. Config no longer lives on the row —
    it's pulled from ``app.ingestion_config`` and stitched in at the response
    boundary so the public API contract stays unchanged.

    ``config_layout`` (canvas node positions) stays on the ``Ingestion`` row
    itself — it's per-ingestion UI state, not part of the versioned config.

    ``warning`` is an optional soft notice the caller (typically a save flow)
    surfaces to the user without aborting — e.g. when share_prepared_docs
    disagrees with a peer ingestion on the same data source.
    """
    return IngestionResponse.model_validate({
        "id": row.id,
        "data_source_id": row.data_source_id,
        "kind": row.kind,
        "name": row.name,
        "ingestion_policy": row.ingestion_policy,
        "share_prepared_docs": row.share_prepared_docs,
        "embedding_provider_id": row.embedding_provider_id,
        "llm_provider_id": row.llm_provider_id,
        "config": config or None,
        "config_layout": row.config_layout,
        "warning": warning,
    })


async def _get_ingestion_or_404(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> Ingestion:
    row = (await db.execute(
        select(Ingestion).where(Ingestion.id == ingestion_id)
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Ingestion not found")
    return row


async def _get_data_source_or_404(
    db: AsyncSession, data_source_id: uuid.UUID,
) -> DataSource:
    row = (await db.execute(
        select(DataSource).where(DataSource.id == data_source_id)
    )).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Data source not found")
    return row


def _validate_kind(kind: str) -> None:
    if kind not in _VALID_KINDS:
        raise HTTPException(
            status_code=400,
            detail=f"kind must be one of {sorted(_VALID_KINDS)}",
        )


def _validate_policy(policy: str) -> None:
    if policy not in _VALID_INGESTION_POLICIES:
        raise HTTPException(
            status_code=400,
            detail=f"ingestion_policy must be one of {sorted(_VALID_INGESTION_POLICIES)}",
        )


async def _validate_provider_existence(
    db: AsyncSession,
    *,
    embedding_provider_id: uuid.UUID | None,
    llm_provider_id: uuid.UUID | None,
) -> None:
    if embedding_provider_id is not None:
        exists = (await db.execute(
            select(EmbeddingProvider.id).where(EmbeddingProvider.id == embedding_provider_id)
        )).scalar_one_or_none()
        if exists is None:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown embedding_provider_id: {embedding_provider_id}",
            )
    if llm_provider_id is not None:
        exists = (await db.execute(
            select(LlmProvider.id).where(LlmProvider.id == llm_provider_id)
        )).scalar_one_or_none()
        if exists is None:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown llm_provider_id: {llm_provider_id}",
            )


def _enforce_provider_rules(
    *,
    kind: str,
    embedding_provider_id: uuid.UUID | None,
    llm_provider_id: uuid.UUID | None,
) -> None:
    """Per-kind provider requirements:
    - kind='rag'     → embedding_provider_id required (llm_provider_id ignored)
    - kind='graph'   → llm_provider_id required (embedding_provider_id optional)
    - kind='tabular' → no providers required (deterministic, no LLM)
    """
    if kind == "rag" and embedding_provider_id is None:
        raise HTTPException(
            status_code=422,
            detail="embedding_provider_id is required for kind='rag'",
        )
    if kind == "graph" and llm_provider_id is None:
        raise HTTPException(
            status_code=422,
            detail="llm_provider_id is required for kind='graph'",
        )


def _validate_tabular_config(config: dict[str, Any] | None) -> None:
    """For kind='tabular', config.tables must parse cleanly."""
    from ....graph.tabular_mapping import TableMappingError, parse_mapping

    try:
        parse_mapping((config or {}).get("tables"))
    except TableMappingError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


async def _enforce_combo_agreement(
    db: AsyncSession,
    *,
    data_source_id: uuid.UUID,
    self_id: uuid.UUID | None,
    share_prepared_docs: bool,
) -> str | None:
    """If a peer ingestion exists on the same DataSource, both rows'
    ``share_prepared_docs`` flags should match. A mismatch is no longer
    a 422 — the canvas saves pipelines sequentially, so peers can transiently
    disagree mid-save and the previous hard-rejection blocked the legitimate
    "flip both at once" workflow. Returns a soft warning string when peers
    disagree (or ``None`` when everything agrees). Callers surface the
    warning to the user but still complete the write.
    """
    rows = (await db.execute(
        select(Ingestion).where(Ingestion.data_source_id == data_source_id)
    )).scalars().all()
    peers = [r for r in rows if r.id != self_id]
    if not peers:
        return None
    mismatches = [p for p in peers if p.share_prepared_docs != share_prepared_docs]
    if not mismatches:
        return None
    descriptions = ", ".join(
        f"{p.kind}({p.id}) share_prepared_docs={p.share_prepared_docs}"
        for p in mismatches
    )
    return (
        "share_prepared_docs disagrees with peer ingestion(s) on the same "
        f"data source: {descriptions}. Doc-sharing only kicks in when every "
        "ingestion on the data source has share_prepared_docs=True."
    )


async def _validate_runtime_config(
    db: AsyncSession,
    *,
    kind: str,
    config: dict[str, Any] | None,
) -> dict[str, Any]:
    try:
        normalized = normalize_runtime_config(kind, config)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not supports_runtime_config(kind):
        return normalized

    collection_id = normalized.get("collection_id")
    if collection_id is not None:
        existing = await repo.get_document_collection_by_id(db, uuid.UUID(collection_id))
        if existing is None:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown collection_id: {collection_id}",
            )

    return normalized


async def create_ingestion(
    db: AsyncSession,
    *,
    data_source_id: uuid.UUID,
    kind: IngestionKind,
    name: str | None,
    ingestion_policy: IngestionPolicy,
    share_prepared_docs: bool,
    embedding_provider_id: uuid.UUID | None,
    llm_provider_id: uuid.UUID | None,
    config: dict[str, Any],
    config_layout: dict[str, Any] | None = None,
) -> IngestionResponse:
    await _get_data_source_or_404(db, data_source_id)

    _validate_kind(kind)
    _validate_policy(ingestion_policy)

    existing = (await db.execute(
        select(Ingestion).where(
            Ingestion.data_source_id == data_source_id,
            Ingestion.kind == kind,
        )
    )).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Ingestion with kind='{kind}' already exists for "
                f"data_source {data_source_id}"
            ),
        )

    _enforce_provider_rules(
        kind=kind,
        embedding_provider_id=embedding_provider_id,
        llm_provider_id=llm_provider_id,
    )
    await _validate_provider_existence(
        db,
        embedding_provider_id=embedding_provider_id,
        llm_provider_id=llm_provider_id,
    )
    config = await _validate_runtime_config(db, kind=kind, config=config)
    if kind == "tabular":
        _validate_tabular_config(config)
    combo_warning = await _enforce_combo_agreement(
        db,
        data_source_id=data_source_id,
        self_id=None,
        share_prepared_docs=share_prepared_docs,
    )

    row = Ingestion(
        data_source_id=data_source_id,
        kind=kind,
        name=name,
        ingestion_policy=ingestion_policy,
        share_prepared_docs=share_prepared_docs,
        embedding_provider_id=embedding_provider_id,
        llm_provider_id=llm_provider_id,
        config_layout=config_layout,
    )
    db.add(row)
    await db.flush()
    # Persist the full normalised config into app.ingestion_config so the
    # versioning surface exists from day one — even when the config dict is
    # empty for kinds that don't need one yet.
    await repo.write_ingestion_config(db, row.id, config or {})
    await db.commit()
    await db.refresh(row)
    return _build_response(row, config or {}, warning=combo_warning)


async def list_ingestions(db: AsyncSession) -> list[IngestionResponse]:
    rows = (await db.execute(
        select(Ingestion).order_by(Ingestion.created_at.asc())
    )).scalars().all()
    return [
        _build_response(r, await repo.get_latest_ingestion_config_dict(db, r.id))
        for r in rows
    ]


async def get_ingestion(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> IngestionResponse:
    row = await _get_ingestion_or_404(db, ingestion_id)
    config = await repo.get_latest_ingestion_config_dict(db, row.id)
    return _build_response(row, config)


async def list_ingestions_for_data_source(
    db: AsyncSession, data_source_id: uuid.UUID,
) -> list[IngestionResponse]:
    rows = (await db.execute(
        select(Ingestion)
        .where(Ingestion.data_source_id == data_source_id)
        .order_by(Ingestion.created_at.asc())
    )).scalars().all()
    return [
        _build_response(r, await repo.get_latest_ingestion_config_dict(db, r.id))
        for r in rows
    ]


async def update_ingestion(
    db: AsyncSession,
    ingestion_id: uuid.UUID,
    *,
    name: str | None,
    ingestion_policy: IngestionPolicy | None,
    share_prepared_docs: bool | None,
    embedding_provider_id: uuid.UUID | None,
    llm_provider_id: uuid.UUID | None,
    config: dict[str, Any] | None,
    config_layout: dict[str, Any] | None = None,
) -> IngestionResponse:
    row = await _get_ingestion_or_404(db, ingestion_id)

    if ingestion_policy is not None:
        _validate_policy(ingestion_policy)

    effective_embedding_provider_id = (
        embedding_provider_id if embedding_provider_id is not None else row.embedding_provider_id
    )
    effective_llm_provider_id = (
        llm_provider_id if llm_provider_id is not None else row.llm_provider_id
    )
    _enforce_provider_rules(
        kind=row.kind,
        embedding_provider_id=effective_embedding_provider_id,
        llm_provider_id=effective_llm_provider_id,
    )
    await _validate_provider_existence(
        db,
        embedding_provider_id=embedding_provider_id,
        llm_provider_id=llm_provider_id,
    )

    combo_warning: str | None = None
    if share_prepared_docs is not None:
        combo_warning = await _enforce_combo_agreement(
            db,
            data_source_id=row.data_source_id,
            self_id=row.id,
            share_prepared_docs=share_prepared_docs,
        )

    if name is not None:
        row.name = name
    if ingestion_policy is not None:
        row.ingestion_policy = ingestion_policy
    if share_prepared_docs is not None:
        row.share_prepared_docs = share_prepared_docs
    if embedding_provider_id is not None:
        row.embedding_provider_id = embedding_provider_id
    if llm_provider_id is not None:
        row.llm_provider_id = llm_provider_id
    if config_layout is not None:
        row.config_layout = config_layout

    # Merge incoming config patch on top of the latest IngestionConfig row,
    # then write the full payload back. Same patch-merge semantics as before.
    current_config = await repo.get_latest_ingestion_config_dict(db, row.id)
    if config is not None:
        merged = dict(current_config)
        merged.update(config)
        merged = await _validate_runtime_config(db, kind=row.kind, config=merged)
        if row.kind == "tabular":
            _validate_tabular_config(merged)
        await repo.write_ingestion_config(db, row.id, merged)
        current_config = merged

    await db.commit()
    await db.refresh(row)
    return _build_response(row, current_config, warning=combo_warning)


async def delete_ingestion(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> None:
    row = await _get_ingestion_or_404(db, ingestion_id)
    # Cascade IngestionConfig rows manually — there's no FK; the table is
    # only conceptually parented by ingestion_id.
    await repo.delete_ingestion_configs(db, row.id)
    await db.delete(row)
    await db.commit()
