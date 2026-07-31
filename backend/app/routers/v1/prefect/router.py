import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....orm.pydantic.prefect import (
    CreatePrefectDeploymentRequest,
    CreatePrefectFlowRequest,
    PrefectDeploymentResponse,
    PrefectFlowResponse,
    PrefectFlowRunTraceResponse,
    PrefectFlowRunResponse,
    UpdatePrefectDeploymentRequest,
    UpdatePrefectFlowRequest,
)
from .service import (
    create_prefect_deployment_run,
    create_prefect_deployment,
    create_prefect_flow,
    delete_prefect_deployment,
    delete_prefect_flow,
    get_prefect_flow_run_trace,
    list_prefect_deployments,
    list_prefect_flow_runs,
    list_prefect_flows,
    update_prefect_deployment,
    update_prefect_flow,
)

router = APIRouter(prefix="/prefect", tags=["prefect"])


@router.post("/flows", response_model=PrefectFlowResponse, status_code=201)
async def create_flow(
    body: CreatePrefectFlowRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_prefect_flow(db, body)


@router.get("/flows", response_model=list[PrefectFlowResponse])
async def list_flows(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_prefect_flows(db, limit=limit, offset=offset)


@router.patch("/flows/{flow_id}", response_model=PrefectFlowResponse)
async def update_flow(
    flow_id: uuid.UUID,
    body: UpdatePrefectFlowRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_prefect_flow(db, flow_id, body)


@router.delete("/flows/{flow_id}", status_code=204)
async def delete_flow(
    flow_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_prefect_flow(db, flow_id)


@router.post("/deployments", response_model=PrefectDeploymentResponse, status_code=201)
async def create_deployment(
    body: CreatePrefectDeploymentRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_prefect_deployment(db, body)


@router.get("/deployments", response_model=list[PrefectDeploymentResponse])
async def list_deployments(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_prefect_deployments(db, limit=limit, offset=offset)


@router.patch("/deployments/{deployment_id}", response_model=PrefectDeploymentResponse)
async def update_deployment(
    deployment_id: uuid.UUID,
    body: UpdatePrefectDeploymentRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_prefect_deployment(db, deployment_id, body)


@router.delete("/deployments/{deployment_id}", status_code=204)
async def delete_deployment(
    deployment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_prefect_deployment(db, deployment_id)


@router.post("/deployments/{deployment_id}/run", response_model=PrefectFlowRunResponse)
async def create_deployment_run(
    deployment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_prefect_deployment_run(db, deployment_id)


@router.get("/flow-runs", response_model=list[PrefectFlowRunResponse])
async def list_flow_runs(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    flow_id: uuid.UUID | None = Query(default=None),
    deployment_id: uuid.UUID | None = Query(default=None),
    state_type: list[str] | None = Query(default=None),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_prefect_flow_runs(
        db,
        limit=limit,
        offset=offset,
        flow_id=flow_id,
        deployment_id=deployment_id,
        state_types=state_type,
    )


@router.get("/flow-runs/{flow_run_id}/trace", response_model=PrefectFlowRunTraceResponse)
async def get_flow_run_trace(
    flow_run_id: uuid.UUID,
    task_runs_limit: int = Query(default=200, ge=1, le=200),
    logs_limit: int = Query(default=200, ge=1, le=200),
    include_graph: bool = Query(default=True),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_prefect_flow_run_trace(
        db,
        flow_run_id,
        task_runs_limit=task_runs_limit,
        logs_limit=logs_limit,
        include_graph=include_graph,
    )
