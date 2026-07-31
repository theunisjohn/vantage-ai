import uuid
from datetime import datetime

from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: uuid.UUID
    collection: uuid.UUID | None
    source_uri: str
    source_hash: str
    doc_type: str
    original_filename: str | None
    status: str
    classification: str
    version: int
    metadata_: dict | None = None
    ingested_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChunkResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    chunk_index: int
    content: str
    section_title: str | None
    page_number: int | None
    classification: str
    created_at: datetime

    model_config = {"from_attributes": True}


class IngestRequest(BaseModel):
    # Provider overrides are still optional and are persisted back onto the
    # targeted ingestion row before the run starts.
    embedding_provider_id: uuid.UUID | None = None
    llm_provider_id: uuid.UUID | None = None
    # Run identity supplied by the caller. Prefect passes its flow_run_id so
    # every ingestion_log row for this run shares it; manual/API triggers omit
    # it and the orchestrator mints a UUID instead. workspace_id is the
    # workspace launching the run (a data source may belong to several).
    flow_run_id: uuid.UUID | None = None
    workspace_id: uuid.UUID | None = None


class IngestJobResponse(BaseModel):
    job_id: uuid.UUID
    data_source_id: uuid.UUID
    status: str


class IngestionLogResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    run_id: uuid.UUID | None
    pipeline_id: uuid.UUID | None
    workspace_id: uuid.UUID | None
    step: str
    status: str
    error_message: str | None
    duration_ms: int | None
    num_chunks: int | None
    embedding_provider_id: uuid.UUID | None
    created_at: datetime

    model_config = {"from_attributes": True}
