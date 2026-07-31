"""Per-chat-turn MLflow run context manager.

Usage from the agent loop / workflow path::

    async with trace_chat_turn(workspace_id, thread_id, ws_config) as span:
        # ... existing logic, plus autolog helper calls ...
        await repo.create_thread_stats(
            ..., mlflow_run_id=span.run_id, mlflow_experiment_id=span.experiment_id,
        )

When MLflow is unreachable, when the global switch is off, or when the
per-workspace toggle ``WorkspaceConfig.config["mlflow"]["enabled"]`` is
false, the context manager yields a :class:`NoOpSpan` — calls into the
autolog helpers detect this and short-circuit. Chat never raises.
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from app.core.logger import get_logger

from .client import get_tracking_client

logger = get_logger("MLFLOW/TRACER")


@dataclass
class TraceSpan:
    """Active per-turn MLflow run handle.

    ``run_id`` and ``experiment_id`` are surfaced so the caller can persist
    them on the corresponding ``ThreadStats`` row for cross-store joins.
    ``enabled`` lets autolog helpers short-circuit cheaply.
    """

    run_id: str | None = None
    experiment_id: str | None = None
    enabled: bool = False
    workspace_id: uuid.UUID | None = None
    thread_id: uuid.UUID | None = None
    started_at: float = field(default_factory=time.monotonic)
    # In-memory accumulators so the "end of turn" tag-set can summarise
    # without re-walking persisted rows.
    tool_call_count: int = 0
    iteration_count: int = 0
    tokens_in_total: int = 0
    tokens_out_total: int = 0


class NoOpSpan(TraceSpan):
    """Returned when MLflow is disabled or unavailable."""


def _workspace_autolog_enabled(ws_config: dict[str, Any] | None) -> bool:
    cfg = (ws_config or {}).get("mlflow") or {}
    return bool(cfg.get("enabled", False))


@asynccontextmanager
async def trace_chat_turn(
    *,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    workspace_config: dict[str, Any] | None,
    path_label: str,
) -> AsyncIterator[TraceSpan]:
    """Wrap a single chat turn in an MLflow run.

    ``path_label`` is the dispatch path (``"agent"`` or ``"workflow"``);
    it's stored as a run tag so observability can split metrics by path.
    """
    if not _workspace_autolog_enabled(workspace_config):
        yield NoOpSpan()
        return
    client = get_tracking_client()
    if client is None:
        yield NoOpSpan()
        return

    span = TraceSpan(workspace_id=workspace_id, thread_id=thread_id)
    experiment_name = f"vantage/workspace/{workspace_id}"
    run_id: str | None = None
    try:
        exp = client.get_experiment_by_name(experiment_name)
        if exp is None:
            experiment_id = client.create_experiment(name=experiment_name)
        else:
            experiment_id = exp.experiment_id
        run = client.create_run(
            experiment_id=experiment_id,
            tags={
                "vantage.path": path_label,
                "vantage.thread_id": str(thread_id),
                "vantage.workspace_id": str(workspace_id),
            },
        )
        span.run_id = run.info.run_id
        span.experiment_id = experiment_id
        span.enabled = True
        run_id = span.run_id
    except Exception as exc:  # noqa: BLE001
        logger.log(
            f"failed to start MLflow run ({exc!r}); turn will run untraced",
            level="error",
        )
        yield NoOpSpan()
        return

    try:
        yield span
        status = "FINISHED"
    except Exception:
        status = "FAILED"
        raise
    finally:
        try:
            elapsed_s = time.monotonic() - span.started_at
            # End-of-turn rollup metrics. These mirror what ThreadStats
            # captures so the optimizer page can read either side without
            # joining mid-run partial state.
            client.log_metric(run_id, "vantage.elapsed_seconds", elapsed_s)
            client.log_metric(run_id, "vantage.tool_calls", float(span.tool_call_count))
            client.log_metric(run_id, "vantage.iterations", float(span.iteration_count))
            client.log_metric(run_id, "vantage.tokens_in", float(span.tokens_in_total))
            client.log_metric(run_id, "vantage.tokens_out", float(span.tokens_out_total))
            client.set_terminated(run_id, status=status)
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"failed to finalise MLflow run {run_id} ({exc!r})",
                level="error",
            )
