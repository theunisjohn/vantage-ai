import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator


LabelValue = str | int | float | bool


class PrefectFlowSpecPayload(BaseModel):
    description: str | None = None
    data_source_id: uuid.UUID
    ingestion_url: str | None = None
    ingestion_method: str = "POST"
    request_body: dict[str, Any] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=60, ge=1, le=3600)
    verify_tls: bool = True


class CreatePrefectFlowRequest(PrefectFlowSpecPayload):
    name: str
    tags: list[str] = Field(default_factory=list)
    labels: dict[str, LabelValue] = Field(default_factory=dict)


class UpdatePrefectFlowRequest(BaseModel):
    description: str | None = None
    data_source_id: uuid.UUID | None = None
    ingestion_url: str | None = None
    ingestion_method: str | None = None
    request_body: dict[str, Any] | None = None
    headers: dict[str, str] | None = None
    timeout_seconds: int | None = Field(default=None, ge=1, le=3600)
    verify_tls: bool | None = None
    tags: list[str] | None = None
    name: str | None = None
    labels: dict[str, LabelValue] | None = None


class PrefectFlowSpecResponse(BaseModel):
    prefect_flow_id: uuid.UUID
    name: str
    description: str | None
    data_source_id: uuid.UUID
    ingestion_url: str
    ingestion_method: str
    request_body: dict[str, Any]
    headers: dict[str, str]
    timeout_seconds: int
    verify_tls: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PrefectFlowResponse(BaseModel):
    id: uuid.UUID
    name: str
    tags: list[str] = Field(default_factory=list)
    labels: dict[str, LabelValue] = Field(default_factory=dict)
    created: datetime | None = None
    updated: datetime | None = None
    spec: PrefectFlowSpecResponse | None = None


class PrefectDeploymentScheduleRequest(BaseModel):
    interval_seconds: int | None = Field(default=None, gt=0)
    cron: str | None = None
    timezone: str | None = None
    anchor_date: datetime | None = None
    active: bool = True
    max_scheduled_runs: int | None = Field(default=1, gt=0)
    slug: str | None = None

    @model_validator(mode="after")
    def validate_schedule(self) -> "PrefectDeploymentScheduleRequest":
        if self.interval_seconds is None and self.cron is None:
            return self
        if self.interval_seconds is not None and self.cron is not None:
            raise ValueError("Specify either interval_seconds or cron, not both.")
        return self


class CreatePrefectDeploymentRequest(BaseModel):
    name: str
    flow_id: uuid.UUID
    description: str | None = None
    work_pool_name: str | None = None
    work_queue_name: str | None = None
    paused: bool = False
    tags: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    job_variables: dict[str, Any] = Field(default_factory=dict)
    schedule: PrefectDeploymentScheduleRequest | None = None
    path: str | None = None
    entrypoint: str | None = None
    version: str | None = None


class UpdatePrefectDeploymentRequest(BaseModel):
    name: str | None = None
    flow_id: uuid.UUID | None = None
    description: str | None = None
    work_pool_name: str | None = None
    work_queue_name: str | None = None
    paused: bool | None = None
    tags: list[str] | None = None
    parameters: dict[str, Any] | None = None
    job_variables: dict[str, Any] | None = None
    schedule: PrefectDeploymentScheduleRequest | None = None
    path: str | None = None
    entrypoint: str | None = None
    version: str | None = None


class PrefectDeploymentResponse(BaseModel):
    id: uuid.UUID
    name: str
    flow_id: uuid.UUID
    flow_name: str | None = None
    description: str | None = None
    paused: bool = False
    status: str | None = None
    tags: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    job_variables: dict[str, Any] = Field(default_factory=dict)
    work_pool_name: str | None = None
    work_queue_name: str | None = None
    entrypoint: str | None = None
    path: str | None = None
    schedules: list[dict[str, Any]] = Field(default_factory=list)
    created: datetime | None = None
    updated: datetime | None = None
    last_polled: datetime | None = None


class PrefectFlowRunResponse(BaseModel):
    id: uuid.UUID
    name: str | None = None
    flow_id: uuid.UUID
    flow_name: str | None = None
    deployment_id: uuid.UUID | None = None
    state_type: str | None = None
    state_name: str | None = None
    tags: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    work_pool_name: str | None = None
    work_queue_name: str | None = None
    run_count: int = 0
    start_time: datetime | None = None
    end_time: datetime | None = None
    expected_start_time: datetime | None = None
    next_scheduled_start_time: datetime | None = None
    total_run_time: float | None = None
    estimated_run_time: float | None = None
    created: datetime | None = None
    updated: datetime | None = None


class PrefectTaskRunResponse(BaseModel):
    id: uuid.UUID
    name: str | None = None
    flow_run_id: uuid.UUID | None = None
    task_key: str | None = None
    state_type: str | None = None
    state_name: str | None = None
    state_message: str | None = None
    tags: list[str] = Field(default_factory=list)
    start_time: datetime | None = None
    end_time: datetime | None = None
    expected_start_time: datetime | None = None
    total_run_time: float | None = None
    estimated_run_time: float | None = None
    created: datetime | None = None
    updated: datetime | None = None


class PrefectLogResponse(BaseModel):
    id: uuid.UUID
    name: str
    level: int
    message: str
    timestamp: datetime
    flow_run_id: uuid.UUID | None = None
    task_run_id: uuid.UUID | None = None
    created: datetime | None = None
    updated: datetime | None = None


class PrefectRunErrorResponse(BaseModel):
    source: str
    message: str
    timestamp: datetime | None = None
    level: int | None = None
    flow_run_id: uuid.UUID | None = None
    task_run_id: uuid.UUID | None = None
    state_type: str | None = None
    state_name: str | None = None


class IngestionLogTraceRow(BaseModel):
    """One runtime.ingestion_log row for a run, joined to the document it
    targeted and (for embed steps) the embedding provider's resolved name.

    The run is linked to the Prefect flow run by run_id == flow_run_id; the
    flow passes its flow_run_id down as the log's run_id.
    """

    id: uuid.UUID
    # Nullable: fetch-phase rows (source access, listing, downloads) precede any
    # document, so they carry no document_id / document_name.
    document_id: uuid.UUID | None = None
    document_name: str | None = None
    pipeline: str
    step: str
    status: str
    error_message: str | None = None
    # Free-form detail for fetch-phase rows (path scanned, file count, filename).
    message: str | None = None
    duration_ms: int | None = None
    num_chunks: int | None = None
    embedding_provider_id: uuid.UUID | None = None
    embedding_provider_name: str | None = None
    created_at: datetime


class AppLogTraceRow(BaseModel):
    """One runtime.app_log row emitted during a run, linked to the Prefect flow
    run by app_log.run_id == flow_run_id (same convention as ingestion_log).

    These are the structured application-level log lines (orchestrator steps,
    data-level pipeline failures, …) that the AppLogger writes; surfacing them
    in the trace modal lets an operator see *why* a run failed alongside the
    Prefect flow logs, without leaving the app. Link ids beyond run_id are
    included so the row can point back at the entity it concerns."""

    id: uuid.UUID
    source: str
    level: str
    message: str
    document_id: uuid.UUID | None = None
    workspace_id: uuid.UUID | None = None
    thread_id: uuid.UUID | None = None
    data_source_id: uuid.UUID | None = None
    ingestion_id: uuid.UUID | None = None
    experiment_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    context: dict[str, Any] | None = None
    created_at: datetime


class PrefectFlowRunTraceResponse(BaseModel):
    flow_run: PrefectFlowRunResponse
    task_runs: list[PrefectTaskRunResponse] = Field(default_factory=list)
    logs: list[PrefectLogResponse] = Field(default_factory=list)
    errors: list[PrefectRunErrorResponse] = Field(default_factory=list)
    ingestion_logs: list[IngestionLogTraceRow] = Field(default_factory=list)
    app_logs: list[AppLogTraceRow] = Field(default_factory=list)
    graph: dict[str, Any] | None = None
