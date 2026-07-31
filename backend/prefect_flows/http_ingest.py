import uuid
from typing import Any

from prefect import flow, task
from prefect.runtime import flow_run

from app.ingestion.orchestrator import run_pipelines


@task(name="run-pipelines")
async def run_pipelines_task(
    data_source_id: str,
    *,
    run_id: str | None = None,
    workspace_id: str | None = None,
    force_reingest: bool = False,
) -> dict[str, Any]:
    # run_id is the Prefect flow_run_id so every ingestion_log row for this
    # flow shares it; fall back to a fresh UUID if the runtime didn't supply
    # one (e.g. running the task standalone outside a flow).
    result = await run_pipelines(
        uuid.UUID(data_source_id),
        run_id=uuid.UUID(run_id) if run_id else uuid.uuid4(),
        workspace_id=uuid.UUID(workspace_id) if workspace_id else None,
        force_reingest=force_reingest,
    )
    return result.as_dict()


@flow(name="vantage-ingest")
async def trigger_ingestion_flow(
    data_source_id: str,
    workspace_id: str | None = None,
    force_reingest: bool = False,
) -> dict[str, Any]:
    # force_reingest overrides every pipeline's ingestion_policy to
    # 'reingest' for this run only — used when actualizing an experiment
    # champion whose chunker config changed, so the index is rebuilt.
    return await run_pipelines_task(
        data_source_id=data_source_id,
        run_id=str(flow_run.id) if flow_run.id else None,
        workspace_id=workspace_id,
        force_reingest=force_reingest,
    )
