"""Read-side helpers for the ``/experiments/observability`` page.

Most queries combine three sources: MLflow runs (server-side metrics),
``ThreadStats`` rows (Vantage-side per-turn telemetry), and the linked
``ThreadMessage`` for the user's question. The MLflow REST API drives the
runs list; ``ThreadStats`` enriches each run with token counts, retrieval
mode, ratings, etc.

When MLflow is unreachable the helpers return what they can derive from
``ThreadStats`` alone — that keeps the page useful even if the tracking
server is down.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger

from ..orm.models.conversation import Thread, ThreadStats
from ..orm.models.llm import LlmProvider
from .client import get_tracking_client

logger = get_logger("MLFLOW/AGGREGATE")


@dataclass
class WorkspaceSummary:
    workspace_id: uuid.UUID
    turns: int
    tokens_in_total: int
    tokens_out_total: int
    rated_good: int
    rated_bad: int
    retrieval_modes: dict[str, int]
    # Counts of router decisions: keys are 'agent' / 'workflow' / '—' (where
    # '—' covers turns when the classifier was disabled and the path is
    # NULL). Distinct from `retrieval_modes` (which retriever variants ran).
    retrieval_paths: dict[str, int]
    avg_elapsed_seconds: float | None
    p95_elapsed_seconds: float | None
    runs_with_mlflow: int
    runs_without_mlflow: int
    window_start: datetime | None
    window_end: datetime | None


async def summarize_workspace(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    since: datetime | None = None,
    until: datetime | None = None,
) -> WorkspaceSummary:
    """Roll up turn-level telemetry for a workspace within a time window.

    ``since`` defaults to 7 days ago; ``until`` defaults to now. Threads
    are filtered by ``workspace_id`` via the ``Thread`` join; only
    ``ThreadStats`` rows on those threads are considered.
    """
    now = datetime.now(tz=timezone.utc)
    since = since or (now - timedelta(days=14))
    until = until or now

    # ``ThreadStats.created_at`` is a naive ``TIMESTAMP WITHOUT TIME ZONE``
    # column (see orm/models/conversation.py). asyncpg refuses to bind a
    # tz-aware Python datetime to a naive column, so normalise inbound
    # bounds to UTC-naive before the query.
    since_db = _to_db_datetime(since)
    until_db = _to_db_datetime(until)

    stmt = (
        select(
            ThreadStats.tokens_in,
            ThreadStats.tokens_out,
            ThreadStats.user_rating,
            ThreadStats.retrieval_mode,
            ThreadStats.retrieval_path,
            ThreadStats.mlflow_run_id,
            ThreadStats.elapsed_ms,
            ThreadStats.created_at,
        )
        .join(Thread, Thread.id == ThreadStats.thread_id)
        .where(Thread.workspace_id == workspace_id)
        .where(ThreadStats.created_at >= since_db)
        .where(ThreadStats.created_at <= until_db)
    )
    rows = list((await db.execute(stmt)).all())

    turns = len(rows)
    tokens_in_total = sum(int(r.tokens_in or 0) for r in rows)
    tokens_out_total = sum(int(r.tokens_out or 0) for r in rows)
    rated_good = sum(1 for r in rows if r.user_rating == 1)
    rated_bad = sum(1 for r in rows if r.user_rating == 0)
    retrieval_modes: dict[str, int] = {}
    for r in rows:
        mode = r.retrieval_mode or "—"
        retrieval_modes[mode] = retrieval_modes.get(mode, 0) + 1
    retrieval_paths: dict[str, int] = {}
    for r in rows:
        path = r.retrieval_path or "—"
        retrieval_paths[path] = retrieval_paths.get(path, 0) + 1
    with_mlflow = sum(1 for r in rows if r.mlflow_run_id)
    without_mlflow = turns - with_mlflow

    # Latency comes from ThreadStats.elapsed_ms (captured by the chat path);
    # MLflow is only consulted for legacy rows where elapsed_ms is NULL —
    # avoids the per-row MLflow round-trip that previously dominated the
    # admin dashboard load.
    elapsed_values: list[float] = []
    legacy_run_ids: list[str] = []
    for r in rows:
        if r.elapsed_ms is not None:
            elapsed_values.append(float(r.elapsed_ms) / 1000.0)
        elif r.mlflow_run_id:
            legacy_run_ids.append(r.mlflow_run_id)
    if legacy_run_ids:
        elapsed_values.extend(_elapsed_seconds_for_runs(legacy_run_ids))
    avg_elapsed = sum(elapsed_values) / len(elapsed_values) if elapsed_values else None
    p95_elapsed = _percentile(elapsed_values, 95.0) if elapsed_values else None

    return WorkspaceSummary(
        workspace_id=workspace_id,
        turns=turns,
        tokens_in_total=tokens_in_total,
        tokens_out_total=tokens_out_total,
        rated_good=rated_good,
        rated_bad=rated_bad,
        retrieval_modes=retrieval_modes,
        retrieval_paths=retrieval_paths,
        avg_elapsed_seconds=avg_elapsed,
        p95_elapsed_seconds=p95_elapsed,
        runs_with_mlflow=with_mlflow,
        runs_without_mlflow=without_mlflow,
        window_start=since,
        window_end=until,
    )


@dataclass
class SystemSummary:
    """System-wide aggregate for the admin dashboard. Mirrors
    :class:`WorkspaceSummary` but with the per-workspace filter dropped, so
    rows from every Thread within the window contribute."""
    turns: int
    tokens_in_total: int
    tokens_out_total: int
    avg_elapsed_seconds: float | None
    window_start: datetime
    window_end: datetime


async def summarize_system(
    db: AsyncSession,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
) -> SystemSummary:
    """System-wide rollup over a time window (default last 24h). Used by the
    admin dashboard's top stat cards (Token Throughput + Avg Latency).

    Latency is computed in pure SQL from ``ThreadStats.elapsed_ms`` — no
    MLflow round-trips. Legacy rows (predating the column) contribute
    ``NULL`` and are dropped by ``AVG`` automatically; if nothing has
    elapsed_ms populated yet the value stays ``None`` and the dashboard
    renders ``—``.
    """
    now = datetime.now(tz=timezone.utc)
    since = since or (now - timedelta(hours=24))
    until = until or now

    since_db = _to_db_datetime(since)
    until_db = _to_db_datetime(until)

    stmt = select(
        func.count().label("turns"),
        func.coalesce(func.sum(ThreadStats.tokens_in), 0).label("tokens_in_total"),
        func.coalesce(func.sum(ThreadStats.tokens_out), 0).label("tokens_out_total"),
        func.avg(ThreadStats.elapsed_ms).label("avg_elapsed_ms"),
    ).where(
        ThreadStats.created_at >= since_db,
        ThreadStats.created_at <= until_db,
    )
    row = (await db.execute(stmt)).one()

    avg_elapsed_seconds = (
        float(row.avg_elapsed_ms) / 1000.0 if row.avg_elapsed_ms is not None else None
    )

    return SystemSummary(
        turns=int(row.turns or 0),
        tokens_in_total=int(row.tokens_in_total or 0),
        tokens_out_total=int(row.tokens_out_total or 0),
        avg_elapsed_seconds=avg_elapsed_seconds,
        window_start=since,
        window_end=until,
    )


@dataclass
class ProviderTokenRow:
    """Per-provider token rollup. ``llm_provider_id`` may be ``None`` for
    legacy/unattributed turns; ``provider_name`` falls back to ``"unknown"``
    in that case."""
    llm_provider_id: uuid.UUID | None
    provider_name: str
    tokens_in_total: int
    tokens_out_total: int
    turns: int


async def summarize_providers(
    db: AsyncSession,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 5,
) -> list[ProviderTokenRow]:
    """Group ThreadStats by ``llm_provider_id`` over the window and return
    the top ``limit`` providers by combined token volume. LEFT JOINs
    ``LlmProvider`` to resolve display names; an unknown / null provider id
    is bucketed as ``"unknown"``."""
    now = datetime.now(tz=timezone.utc)
    since = since or (now - timedelta(hours=24))
    until = until or now

    since_db = _to_db_datetime(since)
    until_db = _to_db_datetime(until)

    tokens_in_sum = func.coalesce(func.sum(ThreadStats.tokens_in), 0).label("tokens_in_total")
    tokens_out_sum = func.coalesce(func.sum(ThreadStats.tokens_out), 0).label("tokens_out_total")
    turns_count = func.count().label("turns")

    stmt = (
        select(
            ThreadStats.llm_provider_id,
            LlmProvider.name,
            tokens_in_sum,
            tokens_out_sum,
            turns_count,
        )
        .join(
            LlmProvider,
            LlmProvider.id == ThreadStats.llm_provider_id,
            isouter=True,
        )
        .where(ThreadStats.created_at >= since_db)
        .where(ThreadStats.created_at <= until_db)
        .group_by(ThreadStats.llm_provider_id, LlmProvider.name)
        .order_by((tokens_in_sum + tokens_out_sum).desc())
        .limit(max(1, min(limit, 50)))
    )
    rows = list((await db.execute(stmt)).all())
    return [
        ProviderTokenRow(
            llm_provider_id=r.llm_provider_id,
            provider_name=r.name or "unknown",
            tokens_in_total=int(r.tokens_in_total or 0),
            tokens_out_total=int(r.tokens_out_total or 0),
            turns=int(r.turns or 0),
        )
        for r in rows
    ]


@dataclass
class RunRow:
    mlflow_run_id: str | None
    thread_id: uuid.UUID
    assistant_message_id: uuid.UUID | None
    user_query: str
    retrieval_mode: str | None
    retrieval_path: str | None
    tool_calls: list[Any] | None
    tokens_in: int
    tokens_out: int
    user_rating: int | None
    elapsed_seconds: float | None
    created_at: datetime


async def count_workspace_runs(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    since: datetime | None = None,
    until: datetime | None = None,
) -> int:
    """Total chat turns for a workspace in the window — the pager's total.
    Mirrors the ``list_recent_runs`` filter so both stay in step."""
    stmt = (
        select(func.count())
        .select_from(ThreadStats)
        .join(Thread, Thread.id == ThreadStats.thread_id)
        .where(Thread.workspace_id == workspace_id)
    )
    if since is not None:
        stmt = stmt.where(ThreadStats.created_at >= _to_db_datetime(since))
    if until is not None:
        stmt = stmt.where(ThreadStats.created_at <= _to_db_datetime(until))
    return int((await db.execute(stmt)).scalar_one() or 0)


async def list_recent_runs(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[RunRow]:
    """Return chat turns for a workspace (newest first), optionally bounded to
    a ``since``/``until`` window and paged via ``limit``/``offset``. Enriched
    with MLflow elapsed-time when available."""
    stmt = (
        select(ThreadStats)
        .join(Thread, Thread.id == ThreadStats.thread_id)
        .where(Thread.workspace_id == workspace_id)
    )
    if since is not None:
        stmt = stmt.where(ThreadStats.created_at >= _to_db_datetime(since))
    if until is not None:
        stmt = stmt.where(ThreadStats.created_at <= _to_db_datetime(until))
    stmt = (
        stmt.order_by(ThreadStats.created_at.desc())
        .limit(max(1, min(limit, 500)))
        .offset(max(0, offset))
    )
    rows = list((await db.execute(stmt)).scalars().all())

    # Elapsed time is read straight off the row (elapsed_ms). Only fall back
    # to MLflow for legacy rows that predate the column; the MLflow lookup
    # is bulk-cached via _elapsed_map_for_runs so it still costs at most one
    # batch round-trip across N legacy rows.
    legacy_run_ids = [
        r.mlflow_run_id for r in rows if r.mlflow_run_id and r.elapsed_ms is None
    ]
    elapsed_map = _elapsed_map_for_runs(legacy_run_ids) if legacy_run_ids else {}
    return [
        RunRow(
            mlflow_run_id=r.mlflow_run_id,
            thread_id=r.thread_id,
            assistant_message_id=r.assistant_message_id,
            user_query=r.user_query,
            retrieval_mode=r.retrieval_mode,
            retrieval_path=r.retrieval_path,
            tool_calls=r.tool_calls,
            tokens_in=int(r.tokens_in or 0),
            tokens_out=int(r.tokens_out or 0),
            user_rating=r.user_rating,
            elapsed_seconds=(
                float(r.elapsed_ms) / 1000.0
                if r.elapsed_ms is not None
                else (elapsed_map.get(r.mlflow_run_id) if r.mlflow_run_id else None)
            ),
            created_at=r.created_at,
        )
        for r in rows
    ]


async def get_run_detail(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    mlflow_run_id: str,
) -> dict[str, Any] | None:
    """Return ``ThreadStats`` + MLflow metrics/params for one turn. ``None``
    if the run id doesn't belong to a ThreadStats row in this workspace
    (basic authorisation)."""
    stmt = (
        select(ThreadStats)
        .join(Thread, Thread.id == ThreadStats.thread_id)
        .where(Thread.workspace_id == workspace_id)
        .where(ThreadStats.mlflow_run_id == mlflow_run_id)
        .limit(1)
    )
    row = (await db.execute(stmt)).scalar_one_or_none()
    if row is None:
        return None
    mlflow_data = _fetch_run_payload(mlflow_run_id) or {}
    return {
        "stats": {
            "thread_id": str(row.thread_id),
            "assistant_message_id": str(row.assistant_message_id) if row.assistant_message_id else None,
            "user_query": row.user_query,
            "assistant_answer": row.assistant_answer,
            "retrieval_mode": row.retrieval_mode,
            "retrieval_path": row.retrieval_path,
            "tool_calls": row.tool_calls,
            "tokens_in": row.tokens_in,
            "tokens_out": row.tokens_out,
            "user_rating": row.user_rating,
            "created_at": row.created_at.isoformat(),
        },
        "mlflow": mlflow_data,
    }


# ---------------------------------------------------------------------------
# MLflow query helpers
# ---------------------------------------------------------------------------


def _fetch_run_payload(run_id: str) -> dict[str, Any] | None:
    client = get_tracking_client()
    if client is None:
        return None
    try:
        run = client.get_run(run_id)
        return {
            "run_id": run.info.run_id,
            "experiment_id": run.info.experiment_id,
            "status": run.info.status,
            "start_time": run.info.start_time,
            "end_time": run.info.end_time,
            "metrics": dict(run.data.metrics or {}),
            "params": dict(run.data.params or {}),
            "tags": dict(run.data.tags or {}),
        }
    except Exception as exc:  # noqa: BLE001
        logger.log(f"get_run({run_id}) failed: {exc!r}")
        return None


def _elapsed_map_for_runs(run_ids: list[str]) -> dict[str, float]:
    if not run_ids:
        return {}
    client = get_tracking_client()
    if client is None:
        return {}
    out: dict[str, float] = {}
    # MLflow's get_run() is one round-trip per id; for the recent-runs list
    # (≤500) that's fine. If this gets hot we can switch to search_runs with
    # a filter expression on run_id IN (...).
    for rid in run_ids:
        try:
            run = client.get_run(rid)
            elapsed = run.data.metrics.get("vantage.elapsed_seconds")
            if elapsed is not None:
                out[rid] = float(elapsed)
        except Exception as exc:  # noqa: BLE001
            logger.log(f"get_run({rid}) failed: {exc!r}")
    return out


def _elapsed_seconds_for_runs(run_ids: list[str]) -> list[float]:
    return list(_elapsed_map_for_runs(run_ids).values())


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    if f == c:
        return s[f]
    return s[f] + (s[c] - s[f]) * (k - f)


def _to_db_datetime(value: datetime) -> datetime:
    """Convert a possibly tz-aware ``datetime`` into the naive UTC form the
    ``ThreadStats.created_at`` column accepts. Naive inputs pass through."""
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)
