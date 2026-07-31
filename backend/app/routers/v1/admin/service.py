"""Service layer for the admin dashboard endpoint.

Aggregates a single response combining workspace count, system-wide
ThreadStats rollup, top providers by token usage, the most recent Prefect
flow runs (for the ingestion-stats table), and a short alert feed from
both Prefect failures and the `runtime.app_log` log sink.

The endpoint runs the underlying queries concurrently — Prefect calls hit
the Prefect API over HTTP, so doing them inline with the DB queries keeps
the dashboard responsive.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger

from ....mlflow.aggregate import (
    ProviderTokenRow,
    SystemSummary,
    summarize_providers,
    summarize_system,
)
from ....orm.models.auth import Group, User
from ....orm.models.documents import AppLog, DocumentCollection
from ....orm.models.workspace import Workspace
from ....orm.pydantic.prefect import PrefectFlowRunResponse
from ....orm.repository import database as repo
from ..prefect.service import list_prefect_flow_runs

logger = get_logger("ADMIN/DASHBOARD")

_WINDOW_HOURS = 24
_PREFECT_RUNS_LIMIT = 50
_PREFECT_SCHEDULED_LIMIT = 10
_ALERT_FAILURE_LIMIT = 5
_SYSTEM_EVENT_LIMIT = 5
_TOP_PROVIDERS_LIMIT = 5
_FAILED_STATES = ("FAILED", "CRASHED")
# Every Prefect state type except SCHEDULED — i.e. runs that were actually
# dispatched (or finished). Queried separately from the scheduled queue:
# schedules pre-create future runs whose expected_start_time sorts above
# everything that already ran, so a single EXPECTED_START_TIME_DESC query
# fills its window with queued runs and drops the executed ones.
_EXECUTED_STATES = (
    "PENDING",
    "RUNNING",
    "PAUSED",
    "CANCELLING",
    "CANCELLED",
    "COMPLETED",
    "FAILED",
    "CRASHED",
)


def _system_summary_response(summary: SystemSummary) -> dict[str, Any]:
    return {
        "turns": summary.turns,
        "tokens_in_total": summary.tokens_in_total,
        "tokens_out_total": summary.tokens_out_total,
        "avg_elapsed_seconds": summary.avg_elapsed_seconds,
        "window_start": summary.window_start.isoformat() if summary.window_start else None,
        "window_end": summary.window_end.isoformat() if summary.window_end else None,
    }


def _provider_row_response(row: ProviderTokenRow) -> dict[str, Any]:
    return {
        "llm_provider_id": str(row.llm_provider_id) if row.llm_provider_id else None,
        "provider_name": row.provider_name,
        "tokens_in_total": row.tokens_in_total,
        "tokens_out_total": row.tokens_out_total,
        "turns": row.turns,
    }


def _flow_run_response(run: PrefectFlowRunResponse) -> dict[str, Any]:
    """JSON-safe serialisation of a Prefect flow run row. ``model_dump`` is
    already JSON-friendly thanks to pydantic, but explicit dict conversion
    here gives us one obvious place to massage the shape if needed."""
    return run.model_dump(mode="json")


# Link columns surfaced to the dashboard so the frontend can render each log
# line as a link back to the entity it concerns. Only non-null ids are emitted.
_APP_LOG_LINK_FIELDS = (
    "document_id",
    "run_id",
    "workspace_id",
    "thread_id",
    "data_source_id",
    "ingestion_id",
    "experiment_id",
    "user_id",
)


def _app_log_response(e: AppLog) -> dict[str, Any]:
    """JSON-safe serialisation of a ``runtime.app_log`` row. Keeps the
    id/source/level/message/created_at shape the frontend already consumes and
    adds any populated link ids (stringified UUIDs) plus the ``context`` bag."""
    payload: dict[str, Any] = {
        "id": str(e.id),
        "source": e.source,
        "level": e.level,
        "message": e.message,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }
    for field in _APP_LOG_LINK_FIELDS:
        value = getattr(e, field)
        if value is not None:
            payload[field] = str(value)
    if e.context:
        payload["context"] = e.context
    return payload


# Corpus sizes need raw SQL: document byte size lives in the JSON metadata
# bag (ingestion nests the connector's byte count under source.size), and
# chunk text volume is an octet_length aggregate. The regex guard keeps a
# stray non-numeric metadata value from failing the whole cast.
_DOCUMENT_STATS_SQL = text(
    """
    SELECT COUNT(*) AS documents,
           COALESCE(SUM(CASE WHEN metadata->'source'->>'size' ~ '^[0-9]+$'
                             THEN (metadata->'source'->>'size')::bigint
                             ELSE 0 END), 0) AS documents_bytes
    FROM runtime.documents
    """
)
_CHUNK_STATS_SQL = text(
    """
    SELECT COUNT(*) AS chunks,
           COALESCE(SUM(octet_length(content)), 0) AS chunks_bytes
    FROM runtime.chunks
    """
)


async def _content_stats(db: AsyncSession) -> dict[str, Any] | None:
    """Corpus + directory totals for the dashboard's second KPI row:
    documents/chunks (with byte volumes), collections, users and groups.
    All-time counts, not windowed — they answer "how much does the platform
    hold", not "what happened lately". Degrades to None so the dashboard
    renders placeholders instead of failing outright."""
    try:
        doc_row = (await db.execute(_DOCUMENT_STATS_SQL)).one()
        chunk_row = (await db.execute(_CHUNK_STATS_SQL)).one()
        collections = (
            await db.execute(select(func.count()).select_from(DocumentCollection))
        ).scalar_one()
        users = (await db.execute(select(func.count()).select_from(User))).scalar_one()
        groups = (await db.execute(select(func.count()).select_from(Group))).scalar_one()
    except Exception as exc:  # noqa: BLE001 — dashboard must not 500 on stats outages
        logger.log(f"content stats fetch failed ({exc!r})", level="warning")
        return None
    return {
        "documents": int(doc_row.documents or 0),
        "documents_bytes": int(doc_row.documents_bytes or 0),
        "chunks": int(chunk_row.chunks or 0),
        "chunks_bytes": int(chunk_row.chunks_bytes or 0),
        "collections": int(collections or 0),
        "users": int(users or 0),
        "groups": int(groups or 0),
    }


async def _count_workspaces(db: AsyncSession) -> int:
    """Cheap COUNT(*) on the workspace table. The user picked 'all workspaces'
    rather than 'active in the last N hours' so this is the right shape."""
    result = await db.execute(select(func.count()).select_from(Workspace))
    return int(result.scalar_one() or 0)


async def _fetch_prefect_runs(db: AsyncSession) -> list[PrefectFlowRunResponse]:
    """Executed runs (newest first) plus a short preview of the scheduled
    queue. The scheduled query sorts ascending so it returns the late/soonest
    runs rather than the furthest-future ones, and is then reversed so the
    merged list stays ordered by expected start time, descending."""
    try:
        executed = await list_prefect_flow_runs(
            db, limit=_PREFECT_RUNS_LIMIT, state_types=list(_EXECUTED_STATES),
        )
        scheduled = await list_prefect_flow_runs(
            db,
            limit=_PREFECT_SCHEDULED_LIMIT,
            state_types=["SCHEDULED"],
            sort="EXPECTED_START_TIME_ASC",
        )
        return list(reversed(scheduled)) + executed
    except Exception as exc:  # noqa: BLE001 — dashboard must not 500 on Prefect outages
        logger.log(f"prefect runs fetch failed ({exc!r})", level="warning")
        return []


async def _fetch_prefect_failures(db: AsyncSession) -> list[PrefectFlowRunResponse]:
    try:
        return await list_prefect_flow_runs(
            db,
            limit=_ALERT_FAILURE_LIMIT,
            state_types=list(_FAILED_STATES),
        )
    except Exception as exc:  # noqa: BLE001
        logger.log(f"prefect failures fetch failed ({exc!r})", level="warning")
        return []


async def admin_dashboard_overview(db: AsyncSession) -> dict[str, Any]:
    """Single-shot overview payload for the admin dashboard. Each individual
    sub-query catches its own exception and degrades to an empty result so
    one outage (e.g. Prefect down, MLflow down) never takes the whole
    dashboard with it."""
    now = datetime.now(tz=timezone.utc)
    since = now - timedelta(hours=_WINDOW_HOURS)

    (
        active_agents,
        system_summary,
        provider_rows,
        prefect_runs,
        prefect_failures,
        system_events,
        content_stats,
    ) = await asyncio.gather(
        _count_workspaces(db),
        summarize_system(db, since=since, until=now),
        summarize_providers(db, since=since, until=now, limit=_TOP_PROVIDERS_LIMIT),
        _fetch_prefect_runs(db),
        _fetch_prefect_failures(db),
        repo.list_recent_app_logs(db, limit=_SYSTEM_EVENT_LIMIT),
        _content_stats(db),
    )

    return {
        "active_agents": active_agents,
        "window_hours": _WINDOW_HOURS,
        "content": content_stats,
        "system": _system_summary_response(system_summary),
        "providers": [_provider_row_response(p) for p in provider_rows],
        "prefect_runs": [_flow_run_response(r) for r in prefect_runs],
        "alerts": {
            "prefect_failures": [_flow_run_response(r) for r in prefect_failures],
            "system_events": [_app_log_response(e) for e in system_events],
        },
    }
