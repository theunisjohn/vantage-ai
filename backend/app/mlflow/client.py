"""Lazy singleton wrapper around `mlflow.tracking.MlflowClient`.

Returns ``None`` whenever MLflow is globally disabled (`settings.mlflow_enabled
= False`) or the tracking server isn't reachable. Callers test for `None`
and no-op, so the chat path stays functional when MLflow is down.
"""

from __future__ import annotations

from threading import Lock
from typing import Any

from app.core.logger import get_logger

from ..core.config import get_settings

logger = get_logger("MLFLOW/CLIENT")

_client: Any | None = None
_resolved: bool = False
_lock = Lock()


def get_tracking_client() -> Any | None:
    """Return a process-wide ``MlflowClient`` or ``None``.

    The first call attempts to construct the client; subsequent calls return
    the cached instance (or ``None``, cached too — we don't retry on the hot
    path). To force a re-attempt after fixing connectivity, call
    :func:`reset_tracking_client`.
    """
    global _client, _resolved
    if _resolved:
        return _client
    with _lock:
        if _resolved:
            return _client
        settings = get_settings()
        if not settings.mlflow_enabled:
            _client = None
            _resolved = True
            return None
        try:
            import mlflow as ml_sdk
            from mlflow.tracking import MlflowClient

            ml_sdk.set_tracking_uri(settings.mlflow_tracking_uri)
            _client = MlflowClient(tracking_uri=settings.mlflow_tracking_uri)
            # Touch the server once so connection errors surface here rather
            # than inside the chat path. search_experiments() with a tiny
            # max_results is the cheapest reachability probe MLflow exposes.
            _client.search_experiments(max_results=1)
            logger.log(
                f"MLflow client ready: tracking_uri={settings.mlflow_tracking_uri}"
            )
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"MLflow client unavailable ({exc!r}); autolog will no-op",
                level="error",
            )
            _client = None
        _resolved = True
        return _client


def reset_tracking_client() -> None:
    """Force the next ``get_tracking_client()`` call to re-resolve. Used by
    tests and by the optimizer router when an admin toggles the global
    switch at runtime."""
    global _client, _resolved
    with _lock:
        _client = None
        _resolved = False
