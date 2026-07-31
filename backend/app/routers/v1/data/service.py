import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from datetime import datetime, timezone

from ....agent.skills.sql import train_sql_skill
from ....core.config import get_settings
from ....core.data_connectors import (
    get_data_connector_spec,
    load_data_connector_registry,
    validate_data_source_payload,
)
from ....core.logger import get_logger
from ....core.secrets_vault import delete_secret, get_secret, set_secret
from ....llm.factory import build_completion_client
from ....orm.models.data import DataConnector, DataSource
from ....orm.models.documents import DocumentCollection, GroupDocumentCollection
from ....orm.models.ingestion import Ingestion
from ....orm.models.llm import LlmProvider
from ....orm.models.workspace import Skill, WorkspaceDataSource
from ....orm.pydantic.data import (
    DataConnectorCatalogueEntry,
    DocumentCollectionResponse,
    TrainSqlSkillResponse,
)
from ....orm.repository import database as repo
from sqlalchemy.exc import IntegrityError

logger = get_logger("DATA/TRAIN_SQL")


def list_connector_catalogue() -> list[DataConnectorCatalogueEntry]:
    """Return every data-connector definition from the registry JSON.

    Reads from :func:`load_data_connector_registry` (lru-cached) so this is
    effectively in-memory after the first call.
    """
    return [
        DataConnectorCatalogueEntry(**spec)
        for spec in load_data_connector_registry().values()
    ]


def _get_connector_spec(vendor: str) -> dict[str, Any]:
    try:
        return get_data_connector_spec(vendor)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


def _connector_secret_fields(vendor: str) -> set[str]:
    spec = _get_connector_spec(vendor)
    fields: set[str] = set()
    for field in spec.get("required_credentials_fields", []) + spec.get(
        "optional_credentials_fields", []
    ):
        if field.get("field_type") in {"password", "json"}:
            fields.add(field["key"])
    return fields


def _connector_vault_key(connector_id: uuid.UUID, field: str) -> str:
    return f"data_connector.{connector_id}.{field}"


def _validate_connector_config(
    vendor: str,
    config: dict[str, Any],
    *,
    partial: bool = False,
) -> None:
    spec = _get_connector_spec(vendor)
    required_keys = {f["key"] for f in spec.get("required_credentials_fields", [])}
    optional_keys = {f["key"] for f in spec.get("optional_credentials_fields", [])}
    allowed_keys = required_keys | optional_keys

    unknown = set(config.keys()) - allowed_keys
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown config fields for '{vendor}': {sorted(unknown)}. "
            f"Allowed: {sorted(allowed_keys)}",
        )

    if not partial:
        missing = required_keys - set(config.keys())
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"Missing required config fields for '{vendor}': {sorted(missing)}",
            )

    field_specs = {
        field["key"]: field
        for field in spec.get("required_credentials_fields", [])
        + spec.get("optional_credentials_fields", [])
    }
    for key, field in field_specs.items():
        if key not in config:
            continue
        field_type = field.get("field_type")
        if field_type == "boolean" and not isinstance(config[key], bool):
            raise HTTPException(status_code=400, detail=f"Field '{key}' must be a boolean")
        if field_type == "list" and not isinstance(config[key], list):
            raise HTTPException(status_code=400, detail=f"Field '{key}' must be a list")
        if field_type == "json" and not isinstance(config[key], (dict, list, str)):
            raise HTTPException(
                status_code=400,
                detail=f"Field '{key}' must be a JSON-compatible object, list, or string",
            )


def _store_connector_config(
    connector_id: uuid.UUID,
    vendor: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    secrets = _connector_secret_fields(vendor)
    clean_config: dict[str, Any] = {}
    for key, value in config.items():
        if key in secrets:
            set_secret(_connector_vault_key(connector_id, key), value)
        else:
            clean_config[key] = value
    return clean_config


def _inject_connector_secrets(
    connector_id: uuid.UUID,
    vendor: str,
    config: dict[str, Any] | None,
) -> dict[str, Any]:
    result = dict(config or {})
    for field in _connector_secret_fields(vendor):
        value = get_secret(_connector_vault_key(connector_id, field))
        if value is not None:
            result[field] = value
    return result


def _delete_connector_secrets(connector_id: uuid.UUID, vendor: str) -> None:
    for field in _connector_secret_fields(vendor):
        try:
            delete_secret(_connector_vault_key(connector_id, field))
        except Exception:
            pass


async def _get_data_connector_or_404(
    db: AsyncSession,
    connector_id: uuid.UUID,
) -> DataConnector:
    row = (
        await db.execute(select(DataConnector).where(DataConnector.id == connector_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Data connector not found")
    return row


async def _get_data_source_or_404(
    db: AsyncSession,
    data_source_id: uuid.UUID,
) -> DataSource:
    row = (
        await db.execute(select(DataSource).where(DataSource.id == data_source_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Data source not found")
    return row


def _normalize_data_source_or_400(
    vendor: str,
    *,
    config: dict[str, Any] | None,
) -> dict[str, Any]:
    try:
        return validate_data_source_payload(vendor, config=config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


async def _hydrate_data_source_for_response(
    db: AsyncSession,
    row: DataSource,
) -> DataSource:
    connector = await _get_data_connector_or_404(db, row.data_connector_id)
    try:
        row.config = validate_data_source_payload(connector.vendor, config=row.config)
    except ValueError:
        pass
    return row


async def create_data_connector(
    db: AsyncSession,
    *,
    name: str,
    vendor: str,
    identifier: str,
    config: dict[str, Any],
) -> DataConnector:
    _get_connector_spec(vendor)
    _validate_connector_config(vendor, config, partial=False)

    row = DataConnector(
        name=name,
        vendor=vendor,
        identifier=identifier,
    )
    db.add(row)
    await db.flush()

    row.config = _store_connector_config(row.id, vendor, config)

    await db.commit()
    await db.refresh(row)
    row.config = _inject_connector_secrets(row.id, row.vendor, row.config)
    return row


async def list_data_connectors(db: AsyncSession) -> list[DataConnector]:
    rows = (await db.execute(select(DataConnector))).scalars().all()
    connectors = list(rows)
    for connector in connectors:
        connector.config = _inject_connector_secrets(
            connector.id,
            connector.vendor,
            connector.config,
        )
    return connectors


async def get_data_connector(
    db: AsyncSession,
    connector_id: uuid.UUID,
) -> DataConnector:
    row = await _get_data_connector_or_404(db, connector_id)
    row.config = _inject_connector_secrets(row.id, row.vendor, row.config)
    return row


async def update_data_connector(
    db: AsyncSession,
    connector_id: uuid.UUID,
    *,
    name: str | None,
    vendor: str | None,
    identifier: str | None,
    config: dict[str, Any] | None,
) -> DataConnector:
    row = await _get_data_connector_or_404(db, connector_id)

    current_config = _inject_connector_secrets(row.id, row.vendor, row.config)
    effective_vendor = vendor if vendor is not None else row.vendor
    vendor_changed = vendor is not None and vendor != row.vendor

    _get_connector_spec(effective_vendor)

    if vendor_changed and config is None:
        raise HTTPException(
            status_code=400,
            detail="Changing a data connector vendor requires a full replacement config",
        )

    if config is not None:
        if vendor_changed:
            _validate_connector_config(effective_vendor, config, partial=False)
        else:
            _validate_connector_config(effective_vendor, config, partial=True)

    if name is not None:
        row.name = name
    if vendor is not None:
        if vendor_changed:
            _delete_connector_secrets(row.id, row.vendor)
            row.config = {}
        row.vendor = vendor
    if identifier is not None:
        row.identifier = identifier

    if config is not None:
        if vendor_changed:
            merged = dict(config)
        else:
            merged = dict(current_config)
            merged.update(config)
        row.config = _store_connector_config(row.id, row.vendor, merged)

    await db.commit()
    await db.refresh(row)
    repo.invalidate_data_connector(row.id)
    row.config = _inject_connector_secrets(row.id, row.vendor, row.config)
    return row


async def delete_data_connector(
    db: AsyncSession,
    connector_id: uuid.UUID,
) -> None:
    row = await _get_data_connector_or_404(db, connector_id)
    linked_source = (
        await db.execute(
            select(DataSource.id).where(DataSource.data_connector_id == connector_id).limit(1)
        )
    ).scalar_one_or_none()
    if linked_source is not None:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete data connector while data sources still reference it",
        )

    _delete_connector_secrets(row.id, row.vendor)
    await db.delete(row)
    await db.commit()
    repo.invalidate_data_connector(connector_id)


async def create_data_source(
    db: AsyncSession,
    *,
    name: str,
    data_connector_id: uuid.UUID,
    config: dict[str, Any],
) -> DataSource:
    connector = await _get_data_connector_or_404(db, data_connector_id)
    _get_connector_spec(connector.vendor)
    normalized_config = _normalize_data_source_or_400(
        connector.vendor,
        config=config,
    )

    row = DataSource(
        name=name,
        data_connector_id=data_connector_id,
        config=normalized_config,
    )
    db.add(row)
    await db.flush()
    await db.commit()
    await db.refresh(row)
    return row


async def list_data_sources(db: AsyncSession) -> list[DataSource]:
    rows = (await db.execute(select(DataSource))).scalars().all()
    sources = list(rows)
    for row in sources:
        await _hydrate_data_source_for_response(db, row)
    return sources


async def get_data_source(
    db: AsyncSession,
    data_source_id: uuid.UUID,
) -> DataSource:
    row = await _get_data_source_or_404(db, data_source_id)
    return await _hydrate_data_source_for_response(db, row)


async def update_data_source(
    db: AsyncSession,
    data_source_id: uuid.UUID,
    *,
    name: str | None,
    data_connector_id: uuid.UUID | None,
    config: dict[str, Any] | None,
) -> DataSource:
    row = await _get_data_source_or_404(db, data_source_id)

    current_connector = await _get_data_connector_or_404(db, row.data_connector_id)
    effective_connector_id = data_connector_id or row.data_connector_id
    connector = await _get_data_connector_or_404(db, effective_connector_id)
    _get_connector_spec(connector.vendor)
    vendor_changed = connector.vendor != current_connector.vendor

    effective_config = dict(config or {}) if vendor_changed else dict(row.config or {})
    if config is not None and not vendor_changed:
        effective_config.update(config)
    # Null values mean "clear this key" — drop them instead of storing None.
    effective_config = {k: v for k, v in effective_config.items() if v is not None}

    normalized_config = _normalize_data_source_or_400(
        connector.vendor,
        config=effective_config,
    )

    if data_connector_id is not None:
        row.data_connector_id = data_connector_id
    if name is not None:
        row.name = name
    row.config = normalized_config

    await db.commit()
    await db.refresh(row)
    return row


async def delete_data_source(
    db: AsyncSession,
    data_source_id: uuid.UUID,
) -> None:
    row = await _get_data_source_or_404(db, data_source_id)
    await db.execute(
        delete(Ingestion).where(Ingestion.data_source_id == data_source_id)
    )
    await db.execute(
        delete(WorkspaceDataSource).where(WorkspaceDataSource.data_source_id == data_source_id)
    )
    await db.delete(row)
    await db.commit()


# ---------------------------------------------------------------------------
# Document collections — CRUD
# ---------------------------------------------------------------------------


def _collection_response(
    row: DocumentCollection, document_count: int = 0,
) -> DocumentCollectionResponse:
    return DocumentCollectionResponse(
        id=row.id,
        name=row.collection_name,
        document_count=document_count,
    )


async def list_document_collections(
    db: AsyncSession,
) -> list[DocumentCollectionResponse]:
    rows = await repo.list_document_collections(db)
    counts = {
        row.id: await repo.count_documents_in_collection(db, row.id) for row in rows
    }
    return [_collection_response(row, counts[row.id]) for row in rows]


async def create_document_collection(
    db: AsyncSession, *, name: str,
) -> DocumentCollectionResponse:
    name = name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Collection name is required.")
    existing = await repo.get_document_collection_by_name(db, name)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Collection name already exists.")
    try:
        row = await repo.create_document_collection(db, name=name)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Collection name already exists.",
        ) from exc
    await db.refresh(row)
    return _collection_response(row, 0)


async def update_document_collection(
    db: AsyncSession,
    collection_id: uuid.UUID,
    *,
    name: str,
) -> DocumentCollectionResponse:
    name = name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Collection name is required.")
    row = await repo.get_document_collection_by_id(db, collection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    if row.collection_name != name:
        clash = await repo.get_document_collection_by_name(db, name)
        if clash is not None and clash.id != collection_id:
            raise HTTPException(
                status_code=409, detail="Collection name already exists.",
            )
        row.collection_name = name
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(
                status_code=409, detail="Collection name already exists.",
            ) from exc
        await db.refresh(row)
    document_count = await repo.count_documents_in_collection(db, collection_id)
    return _collection_response(row, document_count)


async def delete_document_collection(
    db: AsyncSession,
    collection_id: uuid.UUID,
) -> None:
    row = await repo.get_document_collection_by_id(db, collection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    document_count = await repo.count_documents_in_collection(db, collection_id)
    if document_count > 0:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot delete: {document_count} document(s) still reference "
                "this collection. Reassign or remove them first."
            ),
        )
    # Drop group-level grants that referenced this collection so we don't leave
    # dangling rows in app.group_document_collection.
    await db.execute(
        delete(GroupDocumentCollection).where(
            GroupDocumentCollection.document_collection_id == collection_id,
        )
    )
    await repo.delete_document_collection(db, collection_id)
    await db.commit()


# ---------------------------------------------------------------------------
# SQL skill — Train Now
# ---------------------------------------------------------------------------


async def train_sql_skill_endpoint(
    db: AsyncSession,
    *,
    skill_id: uuid.UUID,
    llm_provider_id: uuid.UUID | None,
    config_override: dict[str, Any] | None = None,
) -> TrainSqlSkillResponse:
    """Inspect a SQL skill's configured DB, ask an LLM to summarise it, and
    cache the summary on the skill row. The agent runtime reads
    ``skill.config["_training_summary"]`` and splices it into the tool
    description on every chat turn — so a single Train Now run propagates
    to every workspace the skill is linked to.

    ``llm_provider_id`` is optional; when omitted we use the global default
    LLM provider and fall back to the first available completion-capable
    provider. Either way the chosen provider is echoed in the response so
    the caller can confirm.
    """
    row = (
        await db.execute(select(Skill).where(Skill.id == skill_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Skill not found.")
    if row.identifier != "sql":
        raise HTTPException(
            status_code=400,
            detail="Train is only available for sql skills.",
        )

    provider = await _resolve_train_llm_provider(db, llm_provider_id)
    settings = get_settings()
    try:
        llm_client = build_completion_client(
            provider, timeout=settings.agent_http_timeout,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=(
                f"Failed to build LLM client for provider "
                f"{provider.id}: {exc}"
            ),
        )

    # Train against the live form values when the caller sends them, layered
    # over the persisted config. Underscore keys (cached training artefacts)
    # can't be overridden, and the override itself is never persisted — only
    # the training result below is.
    train_config = dict(row.config or {})
    for key, value in (config_override or {}).items():
        if key.startswith("_"):
            continue
        train_config[key] = value

    try:
        result = await train_sql_skill(train_config, llm_client)
    except ValueError as exc:
        # Misconfigured skill: empty tables, bad driver, no introspect rows.
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        # DB connection / inspect failures land here. The hint helps the
        # operator chase driver / network issues.
        raise HTTPException(
            status_code=400,
            detail=f"SQL training failed: {type(exc).__name__}: {exc}",
        )

    summary = (result.get("summary") or "").strip()
    if not summary:
        raise HTTPException(
            status_code=502,
            detail="LLM returned an empty training summary.",
        )

    trained_at = datetime.now(timezone.utc).isoformat()
    # Persist the cache. Underscore-prefixed keys bypass the registry's
    # unknown-field check (see ``core/skills.validate_skill_config``).
    sample_count = int(result.get("sample_count") or 0)
    sample_rows = dict(result.get("sample_rows") or {})

    merged = dict(row.config or {})
    merged["_training_summary"] = summary
    merged["_training_trained_at"] = trained_at
    merged["_training_llm_provider_id"] = str(provider.id)
    merged["_training_sample_count"] = sample_count
    merged["_training_tables_introspected"] = list(
        result.get("tables_introspected") or []
    )
    row.config = merged
    await db.commit()

    logger.log(
        f"trained sql skill={skill_id} via llm_provider={provider.id} "
        f"tables={len(result.get('tables_introspected') or [])} "
        f"sample_rows={sample_count} "
        f"summary_chars={len(summary)}"
    )

    return TrainSqlSkillResponse(
        summary=summary,
        tables_introspected=list(result.get("tables_introspected") or []),
        sample_count=sample_count,
        sample_rows=sample_rows,
        sample_limit=int(result.get("sample_limit") or 0),
        driver_type=str(result.get("driver_type") or ""),
        llm_provider_id=provider.id,
        trained_at=trained_at,
    )


async def _resolve_train_llm_provider(
    db: AsyncSession,
    llm_provider_id: uuid.UUID | None,
) -> LlmProvider:
    """Pick the provider for SQL training in order of: explicit id →
    global is_default → first activated → first by name. Raises 400 when
    no completion-capable provider exists."""
    if llm_provider_id is not None:
        row = (
            await db.execute(
                select(LlmProvider).where(LlmProvider.id == llm_provider_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(
                status_code=404,
                detail=f"LLM provider {llm_provider_id} not found.",
            )
        return row

    candidates = (
        await db.execute(
            select(LlmProvider).order_by(
                LlmProvider.is_default.desc(),
                LlmProvider.is_activated.desc(),
                LlmProvider.name.asc(),
            )
        )
    ).scalars().all()
    if not candidates:
        raise HTTPException(
            status_code=400,
            detail=(
                "No LLM provider configured. Add one in LLM Providers "
                "before training a SQL skill."
            ),
        )
    return candidates[0]
