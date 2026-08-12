import uuid
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.config import get_settings
from ....core.logger import get_logger
from ....orm.models.documents import AppLog, Document, IngestionLog
from ....orm.models.llm import EmbeddingProvider
from ....orm.models.prefect import PrefectFlowSpec
from ....orm.pydantic.prefect import (
    AppLogTraceRow,
    CreatePrefectDeploymentRequest,
    CreatePrefectFlowRequest,
    IngestionLogTraceRow,
    PrefectDeploymentResponse,
    PrefectFlowResponse,
    PrefectFlowRunTraceResponse,
    PrefectFlowRunResponse,
    PrefectLogResponse,
    PrefectRunErrorResponse,
    PrefectFlowSpecResponse,
    PrefectTaskRunResponse,
    UpdatePrefectDeploymentRequest,
    UpdatePrefectFlowRequest,
)

logger = get_logger("PREFECT/SERVICE")

PREFECT_FILTER_LIMIT_MAX = 200


def _prefect_base_url() -> str:
    return get_settings().prefect_api_url.rstrip("/")


def _prefect_headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    api_version = get_settings().prefect_api_version
    if api_version:
        headers["x-prefect-api-version"] = api_version
    return headers


async def _prefect_request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    query_params: dict[str, Any] | None = None,
) -> Any:
    url = f"{_prefect_base_url()}/{path.lstrip('/')}"
    timeout = get_settings().prefect_api_timeout_seconds

    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            response = await client.request(
                method,
                url,
                headers=_prefect_headers(),
                params=query_params,
                json=json_body,
            )
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Unable to reach Prefect API at {get_settings().prefect_api_url}: {exc}",
        ) from exc

    if response.status_code == 204:
        return None

    if response.is_error:
        detail: Any
        try:
            detail = response.json()
        except ValueError:
            detail = response.text
        raise HTTPException(
            status_code=502 if response.status_code >= 500 else response.status_code,
            detail={"message": "Prefect API request failed", "prefect": detail},
        )

    try:
        return response.json()
    except ValueError:
        return None


def _default_ingestion_url(data_source_id: uuid.UUID) -> str:
    base_url = get_settings().ingestion_api_base_url.rstrip("/")
    return f"{base_url}/ingestion/data-sources/{data_source_id}/ingest"


async def _get_flow_spec_or_404(
    db: AsyncSession,
    flow_id: uuid.UUID,
) -> PrefectFlowSpec:
    row = (
        await db.execute(
            select(PrefectFlowSpec).where(PrefectFlowSpec.prefect_flow_id == flow_id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Managed Prefect flow spec not found")
    return row


def _managed_flow_labels(
    labels: dict[str, str | int | float | bool],
    data_source_id: uuid.UUID,
) -> dict[str, str | int | float | bool]:
    return {
        **labels,
        "vantage_managed": True,
        "vantage_kind": "ingestion",
        "vantage_data_source_id": str(data_source_id),
    }


def _parameter_openapi_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "title": "Vantage Ingestion Flow Parameters",
        "properties": {
            "data_source_id": {"type": "string", "title": "Data Source ID"},
            "workspace_id": {"type": "string", "title": "Workspace ID"},
            "force_reingest": {
                "type": "boolean",
                "title": "Force re-ingest",
                "default": False,
                "description": (
                    "Override every pipeline's ingestion policy to 'reingest' "
                    "for this run only, replacing already-ingested documents."
                ),
            },
        },
        "required": ["data_source_id"],
    }


def _flow_parameters_from_spec(spec: PrefectFlowSpec) -> dict[str, Any]:
    return {
        "data_source_id": str(spec.data_source_id),
    }


def _prefect_filter_limit(limit: int) -> int:
    return max(1, min(limit, PREFECT_FILTER_LIMIT_MAX))


def _build_schedule_payload(schedule: Any | None) -> list[dict[str, Any]] | None:
    if schedule is None:
        return None

    if schedule.interval_seconds is None and schedule.cron is None:
        return []

    schedule_payload: dict[str, Any]
    if schedule.interval_seconds is not None:
        schedule_payload = {"interval": schedule.interval_seconds}
        if schedule.anchor_date is not None:
            schedule_payload["anchor_date"] = schedule.anchor_date.isoformat()
        if schedule.timezone is not None:
            schedule_payload["timezone"] = schedule.timezone
    else:
        schedule_payload = {"cron": schedule.cron}
        if schedule.timezone is not None:
            schedule_payload["timezone"] = schedule.timezone

    item: dict[str, Any] = {
        "active": schedule.active,
        "schedule": schedule_payload,
    }
    if schedule.max_scheduled_runs is not None:
        item["max_scheduled_runs"] = schedule.max_scheduled_runs
    if schedule.slug is not None:
        item["slug"] = schedule.slug
    return [item]


def _spec_response(spec: PrefectFlowSpec | None) -> PrefectFlowSpecResponse | None:
    if spec is None:
        return None
    return PrefectFlowSpecResponse.model_validate(
        {
            "prefect_flow_id": spec.prefect_flow_id,
            "name": spec.name,
            "description": spec.description,
            "data_source_id": spec.data_source_id,
            "ingestion_url": spec.ingestion_url,
            "ingestion_method": spec.ingestion_method,
            "request_body": spec.request_body or {},
            "headers": spec.headers or {},
            "timeout_seconds": spec.timeout_seconds,
            "verify_tls": spec.verify_tls,
            "created_at": spec.created_at,
            "updated_at": spec.updated_at,
        }
    )


def _flow_response(
    flow: dict[str, Any],
    spec: PrefectFlowSpec | None,
) -> PrefectFlowResponse:
    return PrefectFlowResponse.model_validate(
        {
            "id": flow["id"],
            "name": flow["name"],
            "tags": flow.get("tags") or [],
            "labels": flow.get("labels") or {},
            "created": flow.get("created"),
            "updated": flow.get("updated"),
            "spec": _spec_response(spec),
        }
    )


def _deployment_response(
    deployment: dict[str, Any],
    flow_names: dict[uuid.UUID, str],
) -> PrefectDeploymentResponse:
    flow_id = uuid.UUID(str(deployment["flow_id"]))
    return PrefectDeploymentResponse.model_validate(
        {
            "id": deployment["id"],
            "name": deployment["name"],
            "flow_id": flow_id,
            "flow_name": flow_names.get(flow_id),
            "description": deployment.get("description"),
            "paused": deployment.get("paused", False),
            "status": deployment.get("status"),
            "tags": deployment.get("tags") or [],
            "parameters": deployment.get("parameters") or {},
            "job_variables": deployment.get("job_variables") or {},
            "work_pool_name": deployment.get("work_pool_name"),
            "work_queue_name": deployment.get("work_queue_name"),
            "entrypoint": deployment.get("entrypoint"),
            "path": deployment.get("path"),
            "schedules": deployment.get("schedules") or [],
            "created": deployment.get("created"),
            "updated": deployment.get("updated"),
            "last_polled": deployment.get("last_polled"),
        }
    )


def _flow_run_response(
    run: dict[str, Any],
    flow_names: dict[uuid.UUID, str],
) -> PrefectFlowRunResponse:
    flow_id = uuid.UUID(str(run["flow_id"]))
    deployment_id = run.get("deployment_id")
    state = run.get("state") or {}
    return PrefectFlowRunResponse.model_validate(
        {
            "id": run["id"],
            "name": run.get("name"),
            "flow_id": flow_id,
            "flow_name": flow_names.get(flow_id),
            "deployment_id": uuid.UUID(str(deployment_id)) if deployment_id else None,
            "state_type": run.get("state_type") or state.get("type"),
            "state_name": run.get("state_name") or state.get("name"),
            "tags": run.get("tags") or [],
            "parameters": run.get("parameters") or {},
            "work_pool_name": run.get("work_pool_name"),
            "work_queue_name": run.get("work_queue_name"),
            "run_count": run.get("run_count", 0) or 0,
            "start_time": run.get("start_time"),
            "end_time": run.get("end_time"),
            "expected_start_time": run.get("expected_start_time"),
            "next_scheduled_start_time": run.get("next_scheduled_start_time"),
            "total_run_time": run.get("total_run_time"),
            "estimated_run_time": run.get("estimated_run_time"),
            "created": run.get("created"),
            "updated": run.get("updated"),
        }
    )


def _task_run_response(run: dict[str, Any]) -> PrefectTaskRunResponse:
    state = run.get("state") or {}
    return PrefectTaskRunResponse.model_validate(
        {
            "id": run["id"],
            "name": run.get("name"),
            "flow_run_id": run.get("flow_run_id"),
            "task_key": run.get("task_key"),
            "state_type": run.get("state_type") or state.get("type"),
            "state_name": run.get("state_name") or state.get("name"),
            "state_message": state.get("message"),
            "tags": run.get("tags") or [],
            "start_time": run.get("start_time"),
            "end_time": run.get("end_time"),
            "expected_start_time": run.get("expected_start_time"),
            "total_run_time": run.get("total_run_time"),
            "estimated_run_time": run.get("estimated_run_time"),
            "created": run.get("created"),
            "updated": run.get("updated"),
        }
    )


def _log_response(log: dict[str, Any]) -> PrefectLogResponse:
    return PrefectLogResponse.model_validate(
        {
            "id": log["id"],
            "name": log.get("name") or "prefect",
            "level": log.get("level") or 0,
            "message": log.get("message") or "",
            "timestamp": log.get("timestamp"),
            "flow_run_id": log.get("flow_run_id"),
            "task_run_id": log.get("task_run_id"),
            "created": log.get("created"),
            "updated": log.get("updated"),
        }
    )


def _state_error(
    *,
    source: str,
    state_type: str | None,
    state_name: str | None,
    message: str | None,
    timestamp: Any,
    flow_run_id: uuid.UUID | None,
    task_run_id: uuid.UUID | None = None,
) -> PrefectRunErrorResponse | None:
    normalized_state_type = state_type.upper() if state_type else None
    if normalized_state_type not in {"FAILED", "CRASHED", "CANCELLED", "CANCELED"}:
        return None
    return PrefectRunErrorResponse.model_validate(
        {
            "source": source,
            "message": message or state_name or normalized_state_type or "Run failed",
            "timestamp": timestamp,
            "flow_run_id": flow_run_id,
            "task_run_id": task_run_id,
            "state_type": normalized_state_type,
            "state_name": state_name,
        }
    )


def _log_error(log: PrefectLogResponse) -> PrefectRunErrorResponse | None:
    if log.level < 40:
        return None
    return PrefectRunErrorResponse(
        source="log",
        message=log.message,
        timestamp=log.timestamp,
        level=log.level,
        flow_run_id=log.flow_run_id,
        task_run_id=log.task_run_id,
    )


async def create_prefect_flow(
    db: AsyncSession,
    body: CreatePrefectFlowRequest,
) -> PrefectFlowResponse:
    remote_flow = await _prefect_request(
        "POST",
        "/flows/",
        json_body={
            "name": body.name,
            "tags": body.tags,
            "labels": _managed_flow_labels(body.labels, body.data_source_id),
        },
    )

    flow_id = uuid.UUID(str(remote_flow["id"]))
    spec = (
        await db.execute(
            select(PrefectFlowSpec).where(PrefectFlowSpec.prefect_flow_id == flow_id)
        )
    ).scalar_one_or_none()

    ingestion_url = body.ingestion_url or _default_ingestion_url(body.data_source_id)
    if spec is None:
        spec = PrefectFlowSpec(
            prefect_flow_id=flow_id,
            name=body.name,
            description=body.description,
            data_source_id=body.data_source_id,
            ingestion_url=ingestion_url,
            ingestion_method=body.ingestion_method.upper(),
            request_body=body.request_body,
            headers=body.headers,
            timeout_seconds=body.timeout_seconds,
            verify_tls=body.verify_tls,
        )
        db.add(spec)
    else:
        spec.name = body.name
        spec.description = body.description
        spec.data_source_id = body.data_source_id
        spec.ingestion_url = ingestion_url
        spec.ingestion_method = body.ingestion_method.upper()
        spec.request_body = body.request_body
        spec.headers = body.headers
        spec.timeout_seconds = body.timeout_seconds
        spec.verify_tls = body.verify_tls

    await db.commit()
    await db.refresh(spec)
    return _flow_response(remote_flow, spec)


async def list_prefect_flows(
    db: AsyncSession,
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[PrefectFlowResponse]:
    remote_flows = await _prefect_request(
        "POST",
        "/flows/filter",
        json_body={"limit": limit, "offset": offset, "sort": "NAME_ASC"},
    )
    specs = (
        await db.execute(select(PrefectFlowSpec))
    ).scalars().all()
    spec_map = {row.prefect_flow_id: row for row in specs}
    return [
        _flow_response(flow, spec_map.get(uuid.UUID(str(flow["id"]))))
        for flow in remote_flows
    ]


async def update_prefect_flow(
    db: AsyncSession,
    flow_id: uuid.UUID,
    body: UpdatePrefectFlowRequest,
) -> PrefectFlowResponse:
    if body.name is not None:
        raise HTTPException(
            status_code=400,
            detail="Prefect flow names are immutable through this API; delete and recreate the flow.",
        )
    if body.labels is not None:
        raise HTTPException(
            status_code=400,
            detail="Prefect does not expose flow label updates via its current REST PATCH endpoint.",
        )

    spec = await _get_flow_spec_or_404(db, flow_id)

    if body.tags is not None:
        await _prefect_request(
            "PATCH",
            f"/flows/{flow_id}",
            json_body={"tags": body.tags},
        )

    if body.description is not None:
        spec.description = body.description
    if body.data_source_id is not None:
        spec.data_source_id = body.data_source_id
        if body.ingestion_url is None:
            spec.ingestion_url = _default_ingestion_url(body.data_source_id)
    if body.ingestion_url is not None:
        spec.ingestion_url = body.ingestion_url
    if body.ingestion_method is not None:
        spec.ingestion_method = body.ingestion_method.upper()
    if body.request_body is not None:
        spec.request_body = body.request_body
    if body.headers is not None:
        spec.headers = body.headers
    if body.timeout_seconds is not None:
        spec.timeout_seconds = body.timeout_seconds
    if body.verify_tls is not None:
        spec.verify_tls = body.verify_tls

    await db.commit()
    await db.refresh(spec)
    remote_flow = await _prefect_request("GET", f"/flows/{flow_id}")
    return _flow_response(remote_flow, spec)


async def delete_prefect_flow(
    db: AsyncSession,
    flow_id: uuid.UUID,
) -> None:
    await _prefect_request("DELETE", f"/flows/{flow_id}")
    spec = (
        await db.execute(
            select(PrefectFlowSpec).where(PrefectFlowSpec.prefect_flow_id == flow_id)
        )
    ).scalar_one_or_none()
    if spec is not None:
        await db.delete(spec)
        await db.commit()


async def create_prefect_deployment(
    db: AsyncSession,
    body: CreatePrefectDeploymentRequest,
) -> PrefectDeploymentResponse:
    spec = await _get_flow_spec_or_404(db, body.flow_id)
    parameters = {**_flow_parameters_from_spec(spec), **body.parameters}
    schedules = _build_schedule_payload(body.schedule)

    # LOAD-BEARING: `path` and job_variables["working_dir"] must be the same
    # directory. The process worker runs the flow with cwd=working_dir (falling
    # back to a fresh temp dir when unset), and load_flow_from_flow_run then
    # copies `path` into that cwd before importing the entrypoint. Equal paths
    # hit LocalFileSystem.get_directory's from_path == local_path short-circuit,
    # so nothing is copied. Break the equality and you get one of: a multi-GB
    # copytree of the backend dir (.venv included) on every run, or — if you
    # "simplify" by dropping `path` — a crash on '<working_dir>/None', because
    # the loader runs str(None).replace(...) unconditionally.
    source_path = body.path or get_settings().prefect_flow_source_path
    job_variables = {**(body.job_variables or {})}
    job_variables.setdefault("working_dir", source_path)

    payload: dict[str, Any] = {
        "name": body.name,
        "flow_id": str(body.flow_id),
        "description": body.description,
        "paused": body.paused,
        "tags": body.tags,
        "parameters": parameters,
        "job_variables": job_variables,
        "work_pool_name": body.work_pool_name,
        "work_queue_name": body.work_queue_name,
        "path": source_path,
        "entrypoint": body.entrypoint or get_settings().prefect_flow_entrypoint,
        "version": body.version,
        "parameter_openapi_schema": _parameter_openapi_schema(),
        "enforce_parameter_schema": True,
    }
    if schedules is not None:
        payload["schedules"] = schedules

    deployment = await _prefect_request("POST", "/deployments/", json_body=payload)
    return _deployment_response(deployment, {spec.prefect_flow_id: spec.name})


async def list_prefect_deployments(
    db: AsyncSession,
    *,
    limit: int = 100,
    offset: int = 0,
) -> list[PrefectDeploymentResponse]:
    remote_deployments = await _prefect_request(
        "POST",
        "/deployments/filter",
        json_body={"limit": limit, "offset": offset, "sort": "NAME_ASC"},
    )
    specs = (
        await db.execute(select(PrefectFlowSpec))
    ).scalars().all()
    flow_names = {row.prefect_flow_id: row.name for row in specs}
    return [_deployment_response(item, flow_names) for item in remote_deployments]


async def update_prefect_deployment(
    db: AsyncSession,
    deployment_id: uuid.UUID,
    body: UpdatePrefectDeploymentRequest,
) -> PrefectDeploymentResponse:
    if body.flow_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Changing a deployment's flow is not supported; delete and recreate the deployment.",
        )

    current = await _prefect_request("GET", f"/deployments/{deployment_id}")
    flow_id = uuid.UUID(str(current["flow_id"]))
    spec = await _get_flow_spec_or_404(db, flow_id)
    flow_names = {spec.prefect_flow_id: spec.name}

    payload: dict[str, Any] = {}
    if body.name is not None:
        payload["name"] = body.name
    if body.description is not None:
        payload["description"] = body.description
    if body.paused is not None:
        payload["paused"] = body.paused
    if body.tags is not None:
        payload["tags"] = body.tags
    if body.work_pool_name is not None:
        payload["work_pool_name"] = body.work_pool_name
    if body.work_queue_name is not None:
        payload["work_queue_name"] = body.work_queue_name
    # LOAD-BEARING, same invariant as create_prefect_deployment: `path` and
    # job_variables["working_dir"] must stay equal or the flow-code copy stops
    # being a no-op. Two ways a PATCH breaks it, both handled here:
    #   1. Prefect replaces job_variables WHOLESALE, so a partial update that
    #      sends the key without working_dir silently drops it.
    #   2. Changing `path` alone leaves the stored working_dir pointing at the
    #      old directory.
    # So whenever either key moves, re-send both — honouring a working_dir the
    # caller pinned explicitly.
    current_job_variables = current.get("job_variables") or {}
    if body.job_variables is not None or body.path is not None:
        merged = (
            {**body.job_variables}
            if body.job_variables is not None
            else {**current_job_variables}
        )
        if body.job_variables is None or "working_dir" not in body.job_variables:
            merged["working_dir"] = (
                body.path
                if body.path is not None
                else current.get("path") or get_settings().prefect_flow_source_path
            )
        payload["job_variables"] = merged
    if body.path is not None:
        payload["path"] = body.path
    if body.entrypoint is not None:
        payload["entrypoint"] = body.entrypoint
    if body.version is not None:
        payload["version"] = body.version
    if body.parameters is not None:
        payload["parameters"] = {**_flow_parameters_from_spec(spec), **body.parameters}
        payload["parameter_openapi_schema"] = _parameter_openapi_schema()
        payload["enforce_parameter_schema"] = True

    schedules = _build_schedule_payload(body.schedule)
    if schedules is not None:
        payload["schedules"] = schedules

    if payload:
        await _prefect_request("PATCH", f"/deployments/{deployment_id}", json_body=payload)

    deployment = await _prefect_request("GET", f"/deployments/{deployment_id}")
    return _deployment_response(deployment, flow_names)


async def reconcile_deployment_working_dirs() -> int:
    """Repoint deployments at the flow source directory of the running process.

    `path` and job_variables["working_dir"] are absolute host paths frozen into
    each deployment record when it was created, so renaming or moving the
    checkout leaves every deployment pointing at a directory that no longer
    holds the flow code — and every scheduled run then crashes with a
    FileNotFoundError that blames the flow file rather than the deployment.

    Called best-effort from the app lifespan so a moved checkout self-heals on
    the next restart. Returns the number of deployments repointed.
    """
    settings = get_settings()
    source_path = settings.prefect_flow_source_path
    entrypoint = settings.prefect_flow_entrypoint

    # Paged: the filter endpoint caps a single response, and a deployment that
    # fell off the end would keep crashing with no indication why.
    deployments: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = await _prefect_request(
            "POST",
            "/deployments/filter",
            json_body={
                "limit": PREFECT_FILTER_LIMIT_MAX,
                "offset": offset,
                "sort": "NAME_ASC",
            },
        )
        deployments.extend(page)
        if len(page) < PREFECT_FILTER_LIMIT_MAX:
            break
        offset += PREFECT_FILTER_LIMIT_MAX

    repointed = 0
    for deployment in deployments:
        # Only touch deployments this app owns. Anything with a different
        # entrypoint belongs to another codebase (or another runtime layout)
        # and its paths are none of our business.
        if deployment.get("entrypoint") != entrypoint:
            continue

        job_variables = deployment.get("job_variables") or {}
        current_path = deployment.get("path")
        current_working_dir = job_variables.get("working_dir")
        if current_path == source_path and current_working_dir == source_path:
            continue

        # Both keys go out together — job_variables is replaced wholesale by
        # the PATCH, and the two values must end up equal (see
        # create_prefect_deployment for why).
        await _prefect_request(
            "PATCH",
            f"/deployments/{deployment['id']}",
            json_body={
                "path": source_path,
                "job_variables": {**job_variables, "working_dir": source_path},
            },
        )
        logger.log(
            f"Repointed Prefect deployment {deployment.get('name')!r} "
            f"({deployment['id']}): path {current_path!r} -> {source_path!r}, "
            f"working_dir {current_working_dir!r} -> {source_path!r}",
            level="info",
        )
        repointed += 1

    return repointed


async def delete_prefect_deployment(
    db: AsyncSession,
    deployment_id: uuid.UUID,
) -> None:
    del db
    await _prefect_request("DELETE", f"/deployments/{deployment_id}")


async def create_prefect_deployment_run(
    db: AsyncSession,
    deployment_id: uuid.UUID,
) -> PrefectFlowRunResponse:
    remote_run = await _prefect_request(
        "POST",
        f"/deployments/{deployment_id}/create_flow_run",
        json_body={},
    )
    flow_id = uuid.UUID(str(remote_run["flow_id"]))
    spec = await _get_flow_spec_or_404(db, flow_id)
    return _flow_run_response(remote_run, {spec.prefect_flow_id: spec.name})


async def run_ingestion_deployment_for_data_source(
    db: AsyncSession,
    *,
    data_source_id: uuid.UUID,
    workspace_id: uuid.UUID | None = None,
    force_reingest: bool = False,
) -> uuid.UUID | None:
    """Create a flow run on the managed ingestion deployment of a data source,
    so triggers coming from outside the pipelines page (e.g. actualizing an
    experiment champion with re-ingest) are first-class Prefect runs.

    Returns the Prefect flow_run_id, or None when the data source has no
    managed flow spec or no deployment — the caller decides the fallback.
    """
    # A data source can carry several managed flow specs, and not every flow
    # has a deployment — filter across ALL of them and let Prefect return the
    # newest deployment that exists.
    specs = (
        await db.execute(
            select(PrefectFlowSpec).where(
                PrefectFlowSpec.data_source_id == data_source_id
            )
        )
    ).scalars().all()
    if not specs:
        return None

    deployments = await _prefect_request(
        "POST",
        "/deployments/filter",
        json_body={
            "flows": {"id": {"any_": [str(s.prefect_flow_id) for s in specs]}},
            "limit": 1,
            "sort": "CREATED_DESC",
        },
    )
    if not deployments:
        return None
    deployment_id = deployments[0]["id"]

    parameters: dict[str, Any] = {
        "data_source_id": str(data_source_id),
        "force_reingest": force_reingest,
    }
    if workspace_id is not None:
        parameters["workspace_id"] = str(workspace_id)

    json_body = {"parameters": parameters}
    try:
        remote_run = await _prefect_request(
            "POST", f"/deployments/{deployment_id}/create_flow_run", json_body=json_body,
        )
    except HTTPException:
        # Deployments created before force_reingest existed still carry the
        # old parameter schema and may reject the new parameter. Refresh the
        # stored schema once and retry.
        await _prefect_request(
            "PATCH",
            f"/deployments/{deployment_id}",
            json_body={
                "parameter_openapi_schema": _parameter_openapi_schema(),
                "enforce_parameter_schema": True,
            },
        )
        remote_run = await _prefect_request(
            "POST", f"/deployments/{deployment_id}/create_flow_run", json_body=json_body,
        )
    return uuid.UUID(str(remote_run["id"]))


async def list_prefect_flow_runs(
    db: AsyncSession,
    *,
    limit: int = 100,
    offset: int = 0,
    flow_id: uuid.UUID | None = None,
    deployment_id: uuid.UUID | None = None,
    state_types: list[str] | None = None,
    sort: str = "EXPECTED_START_TIME_DESC",
) -> list[PrefectFlowRunResponse]:
    payload: dict[str, Any] = {
        "limit": limit,
        "offset": offset,
        "sort": sort,
    }
    if flow_id is not None:
        payload["flows"] = {"id": {"any_": [str(flow_id)]}}
    if deployment_id is not None:
        payload["deployments"] = {"id": {"any_": [str(deployment_id)]}}
    if state_types:
        payload["flow_runs"] = {
            "state": {"type": {"any_": [s.upper() for s in state_types]}}
        }

    remote_runs = await _prefect_request("POST", "/flow_runs/filter", json_body=payload)
    specs = (await db.execute(select(PrefectFlowSpec))).scalars().all()
    flow_names = {row.prefect_flow_id: row.name for row in specs}
    return [_flow_run_response(run, flow_names) for run in remote_runs]


async def _ingestion_logs_for_run(
    db: AsyncSession,
    flow_run_id: uuid.UUID,
) -> list[IngestionLogTraceRow]:
    """Fetch ingestion_log rows for a Prefect run, joined to the document
    they targeted and the embedding provider name (embed steps only).

    The Prefect flow_run_id is stored as ingestion_log.run_id, so the run id
    is the join key. LEFT joins keep step rows even if the document or the
    embedding provider was since deleted. Ordered oldest-first to mirror the
    Prefect log console above it.
    """
    stmt = (
        select(
            IngestionLog,
            Document.original_filename,
            Document.source_uri,
            EmbeddingProvider.name,
        )
        .select_from(IngestionLog)
        .outerjoin(Document, Document.id == IngestionLog.document_id)
        .outerjoin(
            EmbeddingProvider,
            EmbeddingProvider.id == IngestionLog.embedding_provider_id,
        )
        .where(IngestionLog.run_id == flow_run_id)
        .order_by(IngestionLog.created_at.asc())
    )
    result = await db.execute(stmt)

    rows: list[IngestionLogTraceRow] = []
    for log, filename, source_uri, provider_name in result.all():
        rows.append(
            IngestionLogTraceRow(
                id=log.id,
                document_id=log.document_id,
                document_name=filename or source_uri,
                pipeline=log.pipeline,
                step=log.step,
                status=log.status,
                error_message=log.error_message,
                message=log.message,
                duration_ms=log.duration_ms,
                num_chunks=log.num_chunks,
                embedding_provider_id=log.embedding_provider_id,
                embedding_provider_name=provider_name,
                created_at=log.created_at,
            )
        )
    return rows


async def _app_logs_for_run(
    db: AsyncSession,
    flow_run_id: uuid.UUID,
) -> list[AppLogTraceRow]:
    """Fetch runtime.app_log rows linked to a Prefect run.

    app_log.run_id is set to the Prefect flow_run_id by the orchestrator (same
    convention as ingestion_log), so it's the join key. Ordered oldest-first to
    mirror the Prefect log console above it in the trace modal. Returns [] when
    the run emitted no application logs (e.g. DB logging disabled)."""
    stmt = (
        select(AppLog)
        .where(AppLog.run_id == flow_run_id)
        .order_by(AppLog.created_at.asc())
    )
    logs = (await db.execute(stmt)).scalars().all()
    return [
        AppLogTraceRow(
            id=log.id,
            source=log.source,
            level=log.level,
            message=log.message,
            document_id=log.document_id,
            workspace_id=log.workspace_id,
            thread_id=log.thread_id,
            data_source_id=log.data_source_id,
            ingestion_id=log.ingestion_id,
            experiment_id=log.experiment_id,
            user_id=log.user_id,
            context=log.context,
            created_at=log.created_at,
        )
        for log in logs
    ]


async def get_prefect_flow_run_trace(
    db: AsyncSession,
    flow_run_id: uuid.UUID,
    *,
    task_runs_limit: int = 200,
    logs_limit: int = 200,
    include_graph: bool = True,
) -> PrefectFlowRunTraceResponse:
    task_runs_limit = _prefect_filter_limit(task_runs_limit)
    logs_limit = _prefect_filter_limit(logs_limit)

    remote_run = await _prefect_request("GET", f"/flow_runs/{flow_run_id}")

    specs = (await db.execute(select(PrefectFlowSpec))).scalars().all()
    flow_names = {row.prefect_flow_id: row.name for row in specs}
    flow_run = _flow_run_response(remote_run, flow_names)

    # remote_task_runs = await _prefect_request(
    #     "POST",
    #     "/task_runs/filter",
    #     json_body={
    #         "limit": task_runs_limit,
    #         "offset": 0,
    #         "sort": "EXPECTED_START_TIME_ASC",
    #         "task_runs": {"flow_run_id": {"any_": [str(flow_run_id)]}},
    #     },
    # )
    # task_runs = [_task_run_response(run) for run in remote_task_runs]

    remote_logs = await _prefect_request(
        "POST",
        "/logs/filter",
        json_body={
            "limit": logs_limit,
            "offset": 0,
            "sort": "TIMESTAMP_ASC",
            "logs": {"flow_run_id": {"any_": [str(flow_run_id)]}},
        },
    )
    logs = [_log_response(log) for log in remote_logs]

    ingestion_logs = await _ingestion_logs_for_run(db, flow_run_id)
    app_logs = await _app_logs_for_run(db, flow_run_id)

    # graph = (
    #     await _prefect_request("GET", f"/flow_runs/{flow_run_id}/graph-v2")
    #     if include_graph
    #     else None
    # )

    state = remote_run.get("state") or {}
    # errors = [
    #     error
    #     for error in [
    #         _state_error(
    #             source="flow_run",
    #             state_type=flow_run.state_type,
    #             state_name=flow_run.state_name,
    #             message=state.get("message"),
    #             timestamp=state.get("timestamp") or remote_run.get("end_time"),
    #             flow_run_id=flow_run.id,
    #         ),
    #         *[
    #             _state_error(
    #                 source="task_run",
    #                 state_type=task_run.state_type,
    #                 state_name=task_run.state_name,
    #                 message=task_run.state_message,
    #                 timestamp=task_run.end_time or task_run.start_time,
    #                 flow_run_id=task_run.flow_run_id,
    #                 task_run_id=task_run.id,
    #             )
    #             for task_run in task_runs
    #         ],
    #         *[_log_error(log) for log in logs],
    #     ]
    #     if error is not None
    # ]

    return PrefectFlowRunTraceResponse(
        flow_run=flow_run,
        # task_runs=task_runs,
        logs=logs,
        ingestion_logs=ingestion_logs,
        app_logs=app_logs,
        # errors=errors,
        # graph=graph,
    )
