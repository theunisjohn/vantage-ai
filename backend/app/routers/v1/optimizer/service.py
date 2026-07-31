"""Service layer for the optimizer router.

Phase 1 surfaces observability: aggregated stats and per-run drill-downs.
Phase 2 (sweeps) and Phase 3 (autopilot) extend this same module.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ....mlflow.aggregate import (
    RunRow,
    WorkspaceSummary,
    count_workspace_runs,
    get_run_detail,
    list_recent_runs,
    summarize_workspace,
)


def _workspace_summary_response(summary: WorkspaceSummary) -> dict[str, Any]:
    return {
        "workspace_id": str(summary.workspace_id),
        "turns": summary.turns,
        "tokens_in_total": summary.tokens_in_total,
        "tokens_out_total": summary.tokens_out_total,
        "rated_good": summary.rated_good,
        "rated_bad": summary.rated_bad,
        "retrieval_modes": summary.retrieval_modes,
        "retrieval_paths": summary.retrieval_paths,
        "avg_elapsed_seconds": summary.avg_elapsed_seconds,
        "p95_elapsed_seconds": summary.p95_elapsed_seconds,
        "runs_with_mlflow": summary.runs_with_mlflow,
        "runs_without_mlflow": summary.runs_without_mlflow,
        "window_start": summary.window_start.isoformat() if summary.window_start else None,
        "window_end": summary.window_end.isoformat() if summary.window_end else None,
    }


def _run_row_response(row: RunRow) -> dict[str, Any]:
    return {
        "mlflow_run_id": row.mlflow_run_id,
        "thread_id": str(row.thread_id),
        "assistant_message_id": str(row.assistant_message_id) if row.assistant_message_id else None,
        "user_query": row.user_query,
        "retrieval_mode": row.retrieval_mode,
        "retrieval_path": row.retrieval_path,
        "tool_calls": row.tool_calls,
        "tokens_in": row.tokens_in,
        "tokens_out": row.tokens_out,
        "user_rating": row.user_rating,
        "elapsed_seconds": row.elapsed_seconds,
        "created_at": row.created_at.isoformat(),
    }


async def workspace_observability_summary(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    since: datetime | None,
    until: datetime | None,
) -> dict[str, Any]:
    summary = await summarize_workspace(
        db, workspace_id=workspace_id, since=since, until=until,
    )
    return _workspace_summary_response(summary)


async def workspace_observability_runs(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    limit: int,
    offset: int,
    since: datetime | None,
    until: datetime | None,
) -> dict[str, Any]:
    """Paged chat turns within the same window the summary uses, plus the
    total count so the frontend can page through."""
    rows = await list_recent_runs(
        db,
        workspace_id=workspace_id,
        limit=limit,
        offset=offset,
        since=since,
        until=until,
    )
    total = await count_workspace_runs(
        db, workspace_id=workspace_id, since=since, until=until,
    )
    return {
        "items": [_run_row_response(r) for r in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


async def workspace_observability_run_detail(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    mlflow_run_id: str,
) -> dict[str, Any]:
    detail = await get_run_detail(
        db, workspace_id=workspace_id, mlflow_run_id=mlflow_run_id,
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Run not found for this workspace")
    return detail
