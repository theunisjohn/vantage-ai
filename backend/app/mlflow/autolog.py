"""Per-event log helpers used inside the agent loop and workflow path.

All helpers take the ``TraceSpan`` returned by :func:`tracer.trace_chat_turn`
as the first argument and short-circuit when the span is disabled. Every
MLflow call is wrapped in a try/except → log + swallow; chat never raises
because of MLflow.
"""

from __future__ import annotations

import json
from typing import Any

from app.core.logger import get_logger

from .client import get_tracking_client
from .tracer import TraceSpan

logger = get_logger("MLFLOW/AUTOLOG")


def _safe_str(value: Any, limit: int = 200) -> str:
    """Stringify and clip a tag value (MLflow tag max length is 5000)."""
    try:
        text = value if isinstance(value, str) else json.dumps(value, default=str)
    except Exception:  # noqa: BLE001
        text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _log_metric(span: TraceSpan, key: str, value: float, step: int | None = None) -> None:
    if not span.enabled or not span.run_id:
        return
    client = get_tracking_client()
    if client is None:
        return
    try:
        client.log_metric(span.run_id, key, float(value), step=step)
    except Exception as exc:  # noqa: BLE001
        logger.log(f"log_metric({key}) failed: {exc!r}")


def _log_param(span: TraceSpan, key: str, value: Any) -> None:
    if not span.enabled or not span.run_id:
        return
    client = get_tracking_client()
    if client is None:
        return
    try:
        client.log_param(span.run_id, key, _safe_str(value, limit=500))
    except Exception as exc:  # noqa: BLE001
        logger.log(f"log_param({key}) failed: {exc!r}")


def _set_tag(span: TraceSpan, key: str, value: Any) -> None:
    if not span.enabled or not span.run_id:
        return
    client = get_tracking_client()
    if client is None:
        return
    try:
        client.set_tag(span.run_id, key, _safe_str(value))
    except Exception as exc:  # noqa: BLE001
        logger.log(f"set_tag({key}) failed: {exc!r}")


def log_llm_call(
    span: TraceSpan,
    *,
    iteration: int,
    response: Any,
    latency_ms: float,
    has_tool_calls: bool,
) -> None:
    """Record one ``client.complete(...)`` call inside the agent loop.

    ``iteration`` is the 1-based loop index used as the metric ``step`` so
    the MLflow UI plots tokens/latency over the turn's iterations.
    """
    if not span.enabled:
        return
    usage = (getattr(response, "raw", None) or {}).get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    span.iteration_count = max(span.iteration_count, iteration)
    span.tokens_in_total += prompt_tokens
    span.tokens_out_total += completion_tokens
    _log_metric(span, "llm.prompt_tokens", prompt_tokens, step=iteration)
    _log_metric(span, "llm.completion_tokens", completion_tokens, step=iteration)
    _log_metric(span, "llm.latency_ms", latency_ms, step=iteration)
    _log_metric(span, "llm.has_tool_calls", 1.0 if has_tool_calls else 0.0, step=iteration)


def log_tool_invocation(
    span: TraceSpan,
    *,
    iteration: int,
    tool_name: str,
    arguments: dict[str, Any],
    latency_ms: float,
    error: str | None,
) -> None:
    """Record one ``tool.invoke(...)`` call inside the agent loop."""
    if not span.enabled:
        return
    span.tool_call_count += 1
    _log_metric(span, f"tool.{tool_name}.latency_ms", latency_ms, step=iteration)
    _log_metric(
        span, f"tool.{tool_name}.errors", 1.0 if error else 0.0, step=iteration,
    )
    _set_tag(span, f"tool.{tool_name}.last_args", arguments)


def log_retrieval(span: TraceSpan, *, contribution: Any) -> None:
    """Record the aggregated retrieval ``Contribution`` (agent path) or the
    per-retriever direct_query result (workflow path)."""
    if not span.enabled:
        return
    mode = getattr(contribution, "retrieval_mode", None)
    if mode:
        _set_tag(span, "retrieval.mode", mode)
    trace = getattr(contribution, "trace", None) or {}
    for stream, hits in trace.items():
        try:
            _log_metric(span, f"retrieval.{stream}.hits", float(len(hits)))
        except Exception:  # noqa: BLE001
            continue
    context_block = getattr(contribution, "context_block", None) or ""
    if context_block:
        _log_metric(span, "retrieval.context_chars", float(len(context_block)))


def log_compaction(span: TraceSpan, *, compaction: Any) -> None:
    """Record the result of :func:`agent.memory.compact_history`."""
    if not span.enabled:
        return
    summarised = int(getattr(compaction, "summarised", 0) or 0)
    dropped = int(getattr(compaction, "dropped", 0) or 0)
    if summarised:
        _log_metric(span, "memory.rows_summarised", float(summarised))
    if dropped:
        _log_metric(span, "memory.rows_dropped", float(dropped))


def log_guardrail(
    span: TraceSpan,
    *,
    direction: str,
    decision: Any,
) -> None:
    """Record one guardrail evaluation (input or output direction)."""
    if not span.enabled or decision is None:
        return
    allowed = bool(getattr(decision, "allowed", True))
    categories = list(getattr(decision, "categories", None) or [])
    _log_metric(span, f"guardrail.{direction}.allowed", 1.0 if allowed else 0.0)
    if categories:
        _set_tag(span, f"guardrail.{direction}.categories", categories)


def log_workflow_task(
    span: TraceSpan,
    *,
    kind: str,
    data_source_name: str,
    latency_ms: float,
    error: bool,
) -> None:
    """Record one parallel ``direct_query`` task from the workflow path."""
    if not span.enabled:
        return
    _log_metric(span, f"workflow.{kind}.latency_ms", latency_ms)
    _log_metric(span, f"workflow.{kind}.errors", 1.0 if error else 0.0)
    _set_tag(span, f"workflow.{kind}.last_source", data_source_name)


def log_query(span: TraceSpan, *, user_query: str) -> None:
    """Stamp the user's question as a tag for cross-run discovery."""
    if not span.enabled:
        return
    _set_tag(span, "vantage.user_query", user_query)


def log_classifier(span: TraceSpan, *, path: str, used_classifier: bool) -> None:
    """Record the classifier's path decision (agent path only when the
    classifier ran)."""
    if not span.enabled:
        return
    _set_tag(span, "vantage.classifier.used", str(used_classifier).lower())
    _set_tag(span, "vantage.path", path)
