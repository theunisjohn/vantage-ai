from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....core.logger import get_logger
from ....orm.pydantic.graph import (
    AssertionResponse,
    CypherQueryRequest,
    EntityResponse,
    TypedNeighborResponse,
    TypedNodeLookupResponse,
)
from .service import (
    list_entities_for_document,
    list_neighbors,
    list_typed_neighbors,
    lookup_typed_node_by_pk,
    run_admin_cypher,
)

logger = get_logger("GRAPH/ROUTER")

router = APIRouter(prefix="/graph", tags=["graph"])


@router.get(
    "/documents/{document_id}/entities",
    response_model=list[EntityResponse],
)
async def list_entities_endpoint(
    document_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_entities_for_document(db, document_id, current_user=current_user)


@router.get(
    "/entities/{canonical_id}/neighbors",
    response_model=list[AssertionResponse],
)
async def neighbors_endpoint(
    canonical_id: str,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_neighbors(db, canonical_id, current_user=current_user)


@router.get(
    "/typed/{label}/by-pk",
    response_model=TypedNodeLookupResponse,
)
async def typed_lookup_by_pk_endpoint(
    label: str,
    value: str,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    """Resolve a primary-key value to its derived node id.

    Useful as a starting point for traversal: the tabular pipeline writes
    nodes with deterministic ids derived from ``(label, primary_key)``,
    so callers usually know the PK value (e.g. ``CustomerID=1``) but not
    the SHA1-derived id. Returns 404 if no such node is visible to the
    caller.
    """
    return await lookup_typed_node_by_pk(db, label, value, current_user=current_user)


@router.get(
    "/typed/{label}/{node_id}/neighbors",
    response_model=list[TypedNeighborResponse],
)
async def typed_neighbors_endpoint(
    label: str,
    node_id: str,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    """One-hop traversal for tabular-shaped nodes (typed labels + edges).

    The label and node_id come from the tabular pipeline's deterministic
    id derivation — see :func:`app.graph.tabular_consumer._node_id`.
    """
    return await list_typed_neighbors(db, label, node_id, current_user=current_user)


@router.post(
    "/cypher",
    response_model=list[dict[str, Any]],
)
async def run_cypher_endpoint(
    body: CypherQueryRequest,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await run_admin_cypher(db, body.query, body.params, current_user=current_user)
