from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from ..models.documents import Classification


class EntityResponse(BaseModel):
    canonical_id: str
    canonical_name: str
    type: str
    aliases: list[str] = Field(default_factory=list)
    document_ids: list[uuid.UUID] = Field(default_factory=list)


class AssertionResponse(BaseModel):
    assertion_id: str
    head: EntityResponse
    predicate: str
    tail: EntityResponse
    confidence: float
    classification: Classification
    source_document_id: uuid.UUID
    extracted_at: datetime | None = None
    direction: str


class CypherQueryRequest(BaseModel):
    query: str
    params: dict[str, Any] = Field(default_factory=dict)


class TypedNodeRef(BaseModel):
    """Lightweight ref to a tabular-shaped node returned by /graph/typed/...

    Carries just enough to identify the node and re-traverse from it.
    """
    id: str
    classification: Classification
    data_source_id: uuid.UUID | None = None


class TypedNodeLookupResponse(BaseModel):
    """Result of resolving a (label, primary-key) pair to a node id."""
    id: str
    label: str
    labels: list[str] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)
    classification: Classification
    data_source_id: uuid.UUID | None = None


class TypedNeighborResponse(BaseModel):
    direction: str
    predicate: str
    classification: Classification
    head: TypedNodeRef
    tail: TypedNodeRef
    tail_labels: list[str] = Field(default_factory=list)
    edge_properties: dict[str, Any] = Field(default_factory=dict)
    source_document_id: uuid.UUID | None = None
    data_source_id: uuid.UUID | None = None
