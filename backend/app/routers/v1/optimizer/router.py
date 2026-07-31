"""Optimizer routes — observability (Phase 1), sweeps (Phase 2),
autopilot (Phase 3). Phase 1 endpoints only for now.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from .service import (
    workspace_observability_run_detail,
    workspace_observability_runs,
    workspace_observability_summary,
)

from .experiments_router import router as experiments_router

router = APIRouter(prefix="/optimizer", tags=["optimizer"])

# Phase 2: config experiments live under /optimizer/experiments. Included here
# so the existing optimizer_router registration in main.py picks them up.
router.include_router(experiments_router)


# ---------------------------------------------------------------------------
# Observability
# ---------------------------------------------------------------------------

@router.get("/workspaces/{workspace_id}/observability/summary")
async def get_observability_summary(
    workspace_id: uuid.UUID,
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await workspace_observability_summary(
        db, workspace_id=workspace_id, since=since, until=until,
    )


@router.get("/workspaces/{workspace_id}/observability/runs")
async def get_observability_runs(
    workspace_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await workspace_observability_runs(
        db,
        workspace_id=workspace_id,
        limit=limit,
        offset=offset,
        since=since,
        until=until,
    )


@router.get("/workspaces/{workspace_id}/observability/runs/{mlflow_run_id}")
async def get_observability_run_detail(
    workspace_id: uuid.UUID,
    mlflow_run_id: str,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await workspace_observability_run_detail(
        db, workspace_id=workspace_id, mlflow_run_id=mlflow_run_id,
    )
