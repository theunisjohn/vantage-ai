"""MLflow integration package.

Phase 1 (observability): client + server bootstrap + per-turn tracer +
autolog helpers + aggregate read APIs. Phase 2 (experiments) and Phase 3
(autopilot) live alongside in their own modules (see the plan file).

The `mlflow` SDK is imported inside helpers as ``import mlflow as ml_sdk``
to avoid any ambiguity with this package's own dotted name (``app.mlflow``).
Every public entry point must be safe when the tracking server is
unreachable or globally disabled — chat never raises because of MLflow.
"""
