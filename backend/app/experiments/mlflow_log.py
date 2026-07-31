"""MLflow logging for config experiments.

Distinct from ``app.mlflow.tracer`` (which traces live chat turns into
``vantage/workspace/{id}``). Here we log into a per-experiment MLflow
experiment ``vantage/experiment/{id}`` so trials are directly comparable in
the MLflow UI. Uses ``get_tracking_client()`` directly and never raises —
MLflow being unavailable must not break an experiment run.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.core.logger import get_logger

from ..mlflow.client import get_tracking_client

logger = get_logger("EXPERIMENTS/MLFLOW")


def ensure_experiment(experiment_id: uuid.UUID) -> str | None:
    """Get-or-create the MLflow experiment for a Vantage experiment. Returns
    the MLflow experiment id, or ``None`` when tracking is unavailable."""
    client = get_tracking_client()
    if client is None:
        return None
    name = f"vantage/experiment/{experiment_id}"
    try:
        exp = client.get_experiment_by_name(name)
        return exp.experiment_id if exp is not None else client.create_experiment(name=name)
    except Exception as exc:  # noqa: BLE001
        logger.log(f"failed to ensure MLflow experiment {name} ({exc!r})", level="error")
        return None


def log_trial_run(
    *,
    mlflow_experiment_id: str | None,
    experiment_id: uuid.UUID,
    trial_id: uuid.UUID,
    trial_name: str,
    is_baseline: bool,
    swept_params: dict[str, Any],
    metrics: dict[str, float | None],
) -> str | None:
    """Create one rollup MLflow run for a trial with its averaged metrics and
    swept config params, so the MLflow compare UI works out of the box.
    Returns the MLflow run id (or ``None``)."""
    client = get_tracking_client()
    if client is None or mlflow_experiment_id is None:
        return None
    try:
        run = client.create_run(
            experiment_id=mlflow_experiment_id,
            tags={
                "vantage.experiment_id": str(experiment_id),
                "vantage.trial_id": str(trial_id),
                "vantage.trial_name": trial_name,
                "vantage.is_baseline": "true" if is_baseline else "false",
            },
        )
        run_id = run.info.run_id
        for key, value in swept_params.items():
            client.log_param(run_id, key, _clip(value))
        for key, value in metrics.items():
            if value is not None:
                client.log_metric(run_id, key, float(value))
        client.set_terminated(run_id, status="FINISHED")
        return run_id
    except Exception as exc:  # noqa: BLE001
        logger.log(f"failed to log trial run for {trial_id} ({exc!r})", level="error")
        return None


def tag_champion(mlflow_run_id: str | None) -> None:
    """Mark a trial's rollup run as the champion."""
    client = get_tracking_client()
    if client is None or not mlflow_run_id:
        return
    try:
        client.set_tag(mlflow_run_id, "vantage.champion", "true")
    except Exception as exc:  # noqa: BLE001
        logger.log(f"failed to tag champion run {mlflow_run_id} ({exc!r})", level="error")


def _clip(value: Any, limit: int = 250) -> str:
    s = str(value)
    return s if len(s) <= limit else s[: limit - 1] + "…"
