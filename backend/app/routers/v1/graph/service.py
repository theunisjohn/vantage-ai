from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.logger import get_logger
from ....graph.neo4j_client import AccessContext, get_neo4j_client
from ....orm.models.documents import AccessLog, Classification
from ....orm.pydantic.graph import (
    AssertionResponse,
    EntityResponse,
    TypedNeighborResponse,
    TypedNodeRef,
)

logger = get_logger("GRAPH/SERVICE")


async def build_access_context(
    db: AsyncSession, current_user: dict[str, Any], *, is_admin: bool = False,
) -> AccessContext:
    del db  # workspace lookup no longer needed for graph governance
    return AccessContext(
        # Group-derived classification ceiling (cached JWT claim), the same
        # value the RAG path feeds to the Postgres RLS policies. NOT the role
        # clearance_level: that is an RBAC tier for console/API surfaces and
        # must never widen which classifications a caller can read.
        max_classification=current_user.get("max_classification")
        or Classification.UNCLASSIFIED.value,
        is_admin=is_admin,
        # Collections granted via the caller's groups (cached JWT claim).
        # Graph nodes carry collection_id, and every read filters on this
        # set — no grants means no rows, mirroring the RAG documents policy.
        collection_ids=[
            str(c) for c in (current_user.get("collection_ids") or [])
        ],
    )


async def _log_access(
    db: AsyncSession,
    *,
    user_identity: str,
    query_text: str,
    entity_ids: list[str],
) -> None:
    # `chunks_returned` is reused to record the ids the graph layer surfaced.
    # Cast string ids to UUIDs where possible; skip invalid ones silently so
    # an audit write never blocks a read response.
    uuid_ids: list[uuid.UUID] = []
    for eid in entity_ids:
        try:
            uuid_ids.append(uuid.UUID(eid))
        except ValueError:
            continue
    row = AccessLog(
        security_group="graph",
        user_identity=user_identity,
        query_text=query_text,
        chunks_returned=uuid_ids or None,
    )
    db.add(row)
    await db.commit()


async def list_entities_for_document(
    db: AsyncSession,
    document_id: uuid.UUID,
    *,
    current_user: dict[str, Any],
) -> list[EntityResponse]:
    access = await build_access_context(db, current_user)
    client = await get_neo4j_client()
    rows = await client.get_entities_for_document(document_id, access=access)
    entities = [
        EntityResponse(
            canonical_id=row["canonical_id"],
            canonical_name=row["canonical_name"],
            type=row["type"],
            aliases=list(row.get("aliases") or []),
            document_ids=[uuid.UUID(d) for d in (row.get("document_ids") or []) if _is_uuid(d)],
        )
        for row in rows
    ]
    await _log_access(
        db,
        user_identity=str(current_user.get("sub", "")),
        query_text=f"entities_for_document:{document_id}",
        entity_ids=[e.canonical_id for e in entities],
    )
    return entities


async def list_neighbors(
    db: AsyncSession,
    canonical_id: str,
    *,
    current_user: dict[str, Any],
) -> list[AssertionResponse]:
    access = await build_access_context(db, current_user)
    client = await get_neo4j_client()
    rows = await client.neighbors(canonical_id, access=access)

    out: list[AssertionResponse] = []
    for row in rows:
        head = _entity_from_cypher(row.get("head") or {})
        tail = _entity_from_cypher(row.get("tail") or {})
        if head is None or tail is None:
            continue
        source_doc = row.get("source_document_id")
        try:
            source_uuid = uuid.UUID(source_doc)
        except (TypeError, ValueError):
            continue
        out.append(
            AssertionResponse(
                assertion_id=row["assertion_id"],
                head=head,
                predicate=row.get("predicate") or "",
                tail=tail,
                confidence=float(row.get("confidence") or 0.0),
                classification=row.get("classification") or "UNCLASSIFIED",
                source_document_id=source_uuid,
                extracted_at=None,
                direction=row.get("direction") or "OUT",
            )
        )
    surfaced_ids: list[str] = []
    for a in out:
        surfaced_ids.extend([a.head.canonical_id, a.tail.canonical_id])
    await _log_access(
        db,
        user_identity=str(current_user.get("sub", "")),
        query_text=f"neighbors:{canonical_id}",
        entity_ids=surfaced_ids,
    )
    return out


async def lookup_typed_node_by_pk(
    db: AsyncSession,
    label: str,
    pk_value: str,
    *,
    current_user: dict[str, Any],
) -> dict[str, Any]:
    """Resolve a (label, primary-key value) pair to a node id and properties.

    Hashes (label, pk_value) via the same derivation the tabular consumer
    uses on write, then verifies the node exists and is visible under the
    caller's governance.
    """
    from ....graph.tabular_consumer import _stringify_id, node_id_for

    if not pk_value or not pk_value.strip():
        raise HTTPException(status_code=400, detail="value query parameter is required")

    access = await build_access_context(db, current_user)
    client = await get_neo4j_client()
    # Apply the same normalization the consumer uses on write so callers
    # passing "1" find a node written with PK 1.0.
    normalized_pk = _stringify_id(pk_value)
    derived_id = node_id_for(label, normalized_pk)
    try:
        node = await client.get_typed_node(
            label=label, node_id=derived_id, access=access,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if node is None:
        raise HTTPException(
            status_code=404,
            detail=f"No {label!r} node found for value {pk_value!r}",
        )

    await _log_access(
        db,
        user_identity=str(current_user.get("sub", "")),
        query_text=f"typed_lookup:{label}:{pk_value}",
        entity_ids=[derived_id],
    )
    return {
        "id": derived_id,
        "label": label,
        "labels": list(node.get("labels") or []),
        "properties": {
            k: v for k, v in node.items()
            if k not in {"labels", "data_source_id", "classification", "created_at"}
        },
        "classification": node.get("classification") or "UNCLASSIFIED",
        "data_source_id": node.get("data_source_id"),
    }


async def list_typed_neighbors(
    db: AsyncSession,
    label: str,
    node_id: str,
    *,
    current_user: dict[str, Any],
) -> list[TypedNeighborResponse]:
    """Traverse one hop from a tabular-shaped node.

    Routes through the same governance contract as :func:`list_neighbors`,
    but reads from the typed-edge model written by the tabular pipeline.
    """
    access = await build_access_context(db, current_user)
    client = await get_neo4j_client()
    try:
        rows = await client.neighbors_typed(
            label=label, node_id=node_id, access=access,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    out: list[TypedNeighborResponse] = []
    for row in rows:
        head_node = row.get("head") or {}
        tail_node = row.get("tail") or {}
        if not head_node.get("id") or not tail_node.get("id"):
            continue
        edge_props = dict(row.get("edge_properties") or {})
        # Strip the governance keys we record on every edge — they're
        # already surfaced as top-level fields.
        for k in (
            "data_source_id", "source_document_id", "classification",
            "created_at",
        ):
            edge_props.pop(k, None)

        source_doc = row.get("source_document_id")
        try:
            source_uuid = uuid.UUID(source_doc) if source_doc else None
        except (TypeError, ValueError):
            source_uuid = None
        ds_id = row.get("data_source_id")
        try:
            ds_uuid = uuid.UUID(ds_id) if ds_id else None
        except (TypeError, ValueError):
            ds_uuid = None

        out.append(
            TypedNeighborResponse(
                direction=row.get("direction") or "OUT",
                predicate=row.get("predicate") or "",
                classification=row.get("classification") or "UNCLASSIFIED",
                head=_typed_ref(head_node),
                tail=_typed_ref(tail_node),
                tail_labels=list(row.get("tail_labels") or []),
                edge_properties=edge_props,
                source_document_id=source_uuid,
                data_source_id=ds_uuid,
            )
        )

    surfaced_ids: list[str] = []
    for n in out:
        surfaced_ids.extend([n.head.id, n.tail.id])
    await _log_access(
        db,
        user_identity=str(current_user.get("sub", "")),
        query_text=f"typed_neighbors:{label}:{node_id}",
        entity_ids=surfaced_ids,
    )
    return out


def _typed_ref(node: dict[str, Any]) -> TypedNodeRef:
    ds_id = node.get("data_source_id")
    try:
        ds_uuid = uuid.UUID(ds_id) if ds_id else None
    except (TypeError, ValueError):
        ds_uuid = None
    return TypedNodeRef(
        id=str(node["id"]),
        classification=node.get("classification") or "UNCLASSIFIED",
        data_source_id=ds_uuid,
    )


async def run_admin_cypher(
    db: AsyncSession,
    query: str,
    params: dict[str, Any],
    *,
    current_user: dict[str, Any],
) -> list[dict[str, Any]]:
    access = await build_access_context(db, current_user, is_admin=True)
    client = await get_neo4j_client()
    try:
        rows = await client.run_cypher(query, params, access=access)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    await _log_access(
        db,
        user_identity=str(current_user.get("sub", "")),
        query_text=f"cypher:{query[:200]}",
        entity_ids=[],
    )
    return rows


def _entity_from_cypher(node: dict[str, Any]) -> EntityResponse | None:
    if not node or not node.get("id"):
        return None
    return EntityResponse(
        canonical_id=str(node["id"]),
        canonical_name=str(node.get("canonical_name") or ""),
        type=str(node.get("type") or ""),
        aliases=list(node.get("aliases") or []),
    )


def _is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError):
        return False
    return True
