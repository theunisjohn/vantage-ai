"""Structured-graph consumer for the ``tabular`` ingestion kind.

Reads CSV / XLSX from the configured connector, then writes a property
graph to Neo4j using typed labels (one per table) and typed edges (one
per declared foreign key). No LLM is involved.

The ``tables`` mapping in ``IngestionConfig.config`` is the contract — it names
each file, its label, primary key, optional node properties, and outgoing
foreign keys. See :mod:`app.graph.tabular_mapping` for the schema.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from pathlib import Path
from typing import Any

from ..core.database import AsyncSessionLocal
from ..core.logger import get_logger
from ..ingestion import registry as ingestion_registry
from ..ingestion.logs import log_step
from ..ingestion.types import PreparedDoc
from ..orm.models.documents import Document
from ..orm.models.ingestion import Ingestion
from ..orm.repository import database as repo
from ..rag.ingestion import BYTES_FETCHERS, _load_connector_config
from .neo4j_client import get_neo4j_client
from .tabular_mapping import TableMapping, TableSpec, parse_mapping
from .tabular_parser import ParsedTable, parse_table_bytes

logger = get_logger("GRAPH/TABULAR")


def _stringify_id(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def node_id_for(label: str, pk_value: str) -> str:
    """Deterministic SHA1-derived node id for a tabular row.

    Public so read paths can resolve a primary-key value back to the same
    id the consumer wrote. Identical inputs always produce the same id.
    """
    payload = f"{label}|{pk_value}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


# Backward-compatible private alias retained for the consumer's own writes.
_node_id = node_id_for


def _file_doc_id(data_source_id: uuid.UUID, source_uri: str) -> uuid.UUID:
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, "vantage-tabular")
    return uuid.uuid5(namespace, f"{data_source_id}|{source_uri}")


_TABULAR_EXTS = {".csv", ".xlsx", ".xlsm"}


async def _read_tables(ingestion: Ingestion) -> list[tuple[str, list[ParsedTable], str, str]]:
    """Yield (source_uri, parsed_tables, original_filename, source_hash) per file.

    Vendor-agnostic: iterates the connector's bytes via BYTES_FETCHERS, then
    parses any file with a tabular extension. Files outside the extension
    allow-list are silently skipped — they belong to other pipelines.
    """
    async with AsyncSessionLocal() as db:
        ds = await repo.get_data_source_by_id(db, ingestion.data_source_id)
        if ds is None:
            raise ValueError(f"DataSource not found: {ingestion.data_source_id}")
        connector = await repo.get_data_connector_by_id(db, ds.data_connector_id)
        if connector is None:
            raise ValueError(f"DataConnector not found: {ds.data_connector_id}")
        connector_cfg = _load_connector_config(connector)

    fetcher = BYTES_FETCHERS.get(connector.vendor)
    if fetcher is None:
        raise ValueError(
            f"Tabular ingestion is not supported for vendor {connector.vendor!r}. "
            f"Supported: {sorted(BYTES_FETCHERS)}"
        )

    items: list[tuple[str, list[ParsedTable], str, str]] = []
    async for raw in fetcher(ds, connector, connector_cfg):
        suffix = Path(raw.original_filename).suffix.lower()
        if suffix not in _TABULAR_EXTS:
            continue
        try:
            parsed = parse_table_bytes(raw.original_filename, raw.data)
        except Exception as exc:  # noqa: BLE001
            logger.log(f"tabular: parse failed for {raw.source_uri}: {exc!r}")
            continue
        items.append((raw.source_uri, parsed, raw.original_filename, raw.source_hash))
    return items


async def _ensure_document(
    *,
    data_source_id: uuid.UUID,
    source_uri: str,
    source_hash: str,
    original_filename: str,
    classification,
    collection_id: uuid.UUID | None,
) -> tuple[uuid.UUID, bool]:
    """Register or re-use a :class:`Document` row for the source file."""
    async with AsyncSessionLocal() as db:
        existing = await repo.list_documents_by_source_uri(
            db, source_uri=source_uri, data_source_id=data_source_id,
        )
        for doc_id, src_hash in existing:
            if src_hash == source_hash:
                return doc_id, False

        if existing:
            stale_doc_ids = [d for d, _ in existing]
            await repo.delete_documents_with_chunks(db, stale_doc_ids)
            # Drop the stale Document nodes (and their edges) from Neo4j too;
            # typed row nodes merge on stable ids and are refreshed in place
            # by the write below. Best-effort — see prepare's replace path.
            try:
                client = await get_neo4j_client()
                await client.delete_documents(stale_doc_ids)
            except Exception as exc:  # noqa: BLE001
                logger.log(
                    f"tabular: graph purge failed for {len(stale_doc_ids)} "
                    f"replaced doc(s) of uri={source_uri}: {exc!r}"
                )

        doc_id = uuid.uuid4()
        doc = Document(
            id=doc_id,
            collection=collection_id,
            data_source_id=data_source_id,
            source_uri=source_uri,
            source_hash=source_hash,
            doc_type="text/csv" if source_uri.lower().endswith(".csv") else "application/vnd.ms-excel",
            original_filename=original_filename,
            status="prepared",
            classification=classification,
            version=1,
            metadata_=None,
        )
        db.add(doc)
        await db.flush()
        await db.commit()
        return doc_id, True


def _node_properties(spec: TableSpec, row: dict[str, object]) -> dict[str, Any]:
    if spec.node_properties:
        return {k: row.get(k) for k in spec.node_properties if k in row}
    # Default: every column except the PK, which is encoded into the node id.
    return {k: v for k, v in row.items() if k != spec.primary_key}


async def extract_and_write_tabular_graph(
    prepared: list[PreparedDoc],
    ctx: dict[str, Any],
) -> dict[str, Any]:
    """Tabular pipeline entry point. ``prepared`` is ignored — the tabular
    consumer reads tables directly from the configured connector rather
    than reusing text-prepared Documents."""
    del prepared  # intentionally unused; tabular owns its own fetch

    ingestion: Ingestion = ctx["ingestion"]
    classification = ctx["classification"]
    collection_id: uuid.UUID | None = ctx.get("collection_id")
    data_source_id: uuid.UUID = ctx["data_source_id"]

    cfg: dict[str, Any] = ctx.get("ingestion_config") or {}
    mapping: TableMapping = parse_mapping(cfg.get("tables"))

    client = await get_neo4j_client()
    for spec in mapping.tables.values():
        await client.ensure_typed_constraint(spec.label)

    files = await _read_tables(ingestion)
    if not files:
        logger.log(f"tabular: no files matched for ingestion={ingestion.id}")
        return {"documents_processed": 0, "nodes_upserted": 0, "edges_upserted": 0}

    # ------------------------------------------------------------------
    # Pass 1 — register Documents and write all nodes.
    # We need every node before writing edges so MATCH-by-id succeeds.
    # ------------------------------------------------------------------
    nodes_upserted = 0
    docs_processed = 0
    file_specs: list[tuple[ParsedTable, TableSpec, uuid.UUID]] = []

    for source_uri, parsed_tables, original_filename, source_hash in files:
        doc_id, is_new = await _ensure_document(
            data_source_id=data_source_id,
            source_uri=source_uri,
            source_hash=source_hash,
            original_filename=original_filename,
            classification=classification,
            collection_id=collection_id,
        )
        docs_processed += 1

        for parsed in parsed_tables:
            spec = _resolve_spec(mapping, parsed)
            if spec is None:
                logger.log(
                    f"tabular: no mapping for {parsed.file}"
                    + (f" sheet={parsed.sheet}" if parsed.sheet else "")
                    + "; skipping"
                )
                continue
            file_specs.append((parsed, spec, doc_id))

            t0 = time.monotonic()
            for row in parsed.rows:
                pk_val = _stringify_id(row.get(spec.primary_key))
                if not pk_val:
                    continue
                await client.upsert_typed_node(
                    label=spec.label,
                    node_id=_node_id(spec.label, pk_val),
                    properties=_node_properties(spec, row),
                    data_source_id=data_source_id,
                    document_id=doc_id,
                    classification=classification,
                    collection_id=collection_id,
                )
                nodes_upserted += 1
            await _log(
                doc_id,
                step=f"tabular_nodes:{spec.label}",
                status="success",
                duration_ms=int((time.monotonic() - t0) * 1000),
            )

    # ------------------------------------------------------------------
    # Pass 2 — edges. Only write an edge when both endpoints exist.
    # ------------------------------------------------------------------
    edges_upserted = 0
    for parsed, spec, doc_id in file_specs:
        if not spec.foreign_keys:
            continue
        t0 = time.monotonic()
        for row in parsed.rows:
            head_pk = _stringify_id(row.get(spec.primary_key))
            if not head_pk:
                continue
            head_node_id = _node_id(spec.label, head_pk)

            for fk in spec.foreign_keys:
                target_spec = mapping.by_label(fk.target)
                if target_spec is None:
                    continue
                tail_pk = _stringify_id(row.get(fk.column))
                if not tail_pk:
                    continue
                tail_node_id = _node_id(target_spec.label, tail_pk)

                if fk.direction == "out":
                    h_label, h_id, t_label, t_id = (
                        spec.label, head_node_id, target_spec.label, tail_node_id,
                    )
                else:
                    h_label, h_id, t_label, t_id = (
                        target_spec.label, tail_node_id, spec.label, head_node_id,
                    )

                edge_props = {
                    col: row.get(col) for col in fk.edge_properties if col in row
                }

                await client.upsert_typed_edge(
                    head_label=h_label,
                    head_id=h_id,
                    edge_type=fk.edge,
                    tail_label=t_label,
                    tail_id=t_id,
                    properties=edge_props,
                    data_source_id=data_source_id,
                    document_id=doc_id,
                    classification=classification,
                    collection_id=collection_id,
                )
                edges_upserted += 1
        await _log(
            doc_id,
            step=f"tabular_edges:{spec.label}",
            status="success",
            duration_ms=int((time.monotonic() - t0) * 1000),
        )

    # Mark Documents as graph_built for the standard skip-if-built behaviour.
    async with AsyncSessionLocal() as db:
        seen: set[uuid.UUID] = set()
        for _, _, doc_id in file_specs:
            if doc_id in seen:
                continue
            seen.add(doc_id)
            doc = await _load_document(db, doc_id)
            if doc is not None and doc.status in {"prepared", "rag_indexed"}:
                doc.status = "graph_built"
        await db.commit()

    return {
        "documents_processed": docs_processed,
        "nodes_upserted": nodes_upserted,
        "edges_upserted": edges_upserted,
    }


def _resolve_spec(mapping: TableMapping, parsed: ParsedTable) -> TableSpec | None:
    # Match by exact filename first; fall back to sheet name for XLSX.
    if parsed.file in mapping.tables:
        return mapping.tables[parsed.file]
    if parsed.sheet and parsed.sheet in mapping.tables:
        return mapping.tables[parsed.sheet]
    return None


async def _load_document(db, doc_id: uuid.UUID) -> Document | None:
    from sqlalchemy import select

    result = await db.execute(select(Document).where(Document.id == doc_id))
    return result.scalar_one_or_none()


async def _log(
    doc_id: uuid.UUID,
    *,
    step: str,
    status: str,
    duration_ms: int | None = None,
    error_message: str | None = None,
) -> None:
    async with AsyncSessionLocal() as session:
        await log_step(
            session,
            pipeline="tabular",
            document_id=doc_id,
            step=step,
            status=status,
            duration_ms=duration_ms,
            error_message=error_message,
        )
        await session.commit()


# Register on import.
ingestion_registry.register("tabular", extract_and_write_tabular_graph)
