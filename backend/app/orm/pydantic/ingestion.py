import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

IngestionPolicy = Literal["reingest", "skip"]
IngestionKind = Literal["rag", "graph", "tabular"]


class CreateIngestionRequest(BaseModel):
    data_source_id: uuid.UUID
    kind: IngestionKind
    name: str | None = None
    ingestion_policy: IngestionPolicy = "skip"
    share_prepared_docs: bool = False
    embedding_provider_id: uuid.UUID | None = None
    llm_provider_id: uuid.UUID | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    config_layout: dict[str, Any] | None = None


class UpdateIngestionRequest(BaseModel):
    name: str | None = None
    ingestion_policy: IngestionPolicy | None = None
    share_prepared_docs: bool | None = None
    embedding_provider_id: uuid.UUID | None = None
    llm_provider_id: uuid.UUID | None = None
    config: dict[str, Any] | None = None
    config_layout: dict[str, Any] | None = None


class IngestionResponse(BaseModel):
    id: uuid.UUID
    data_source_id: uuid.UUID
    kind: IngestionKind
    name: str | None
    ingestion_policy: IngestionPolicy
    share_prepared_docs: bool
    embedding_provider_id: uuid.UUID | None
    llm_provider_id: uuid.UUID | None
    config: dict[str, Any] | None
    config_layout: dict[str, Any] | None
    # Soft warnings the caller should surface in the UI but which did NOT
    # block the write (e.g. share_prepared_docs mismatch with a peer
    # ingestion). Absent on success-only responses.
    warning: str | None = None

    model_config = {"from_attributes": True}
