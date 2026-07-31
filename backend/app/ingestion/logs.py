from __future__ import annotations

import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from ..orm.models.documents import IngestionLog


async def log_step(
    db: AsyncSession,
    *,
    pipeline: str,
    document_id: uuid.UUID | None,
    step: str,
    status: str,
    error_message: str | None = None,
    message: str | None = None,
    duration_ms: int | None = None,
    run_id: uuid.UUID | None = None,
    pipeline_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    num_chunks: int | None = None,
    embedding_provider_id: uuid.UUID | None = None,
) -> None:
    db.add(IngestionLog(
        document_id=document_id,
        pipeline=pipeline,
        step=step,
        status=status,
        error_message=error_message,
        message=message,
        duration_ms=duration_ms,
        run_id=run_id,
        pipeline_id=pipeline_id,
        workspace_id=workspace_id,
        num_chunks=num_chunks,
        embedding_provider_id=embedding_provider_id,
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# Fetch-phase event collection
# ---------------------------------------------------------------------------
#
# Fetchers (app/rag/ingestion.py) are async generators with no DB session and
# fixed signatures. They emit structured events into a context-local collector
# instead; prepare.py installs the collector for the duration of a fetch and
# drains it into ingestion_log with the run context it already holds. Using a
# ContextVar keeps the fetcher signatures untouched and is safe across the
# concurrent ingestion runs the orchestrator may launch.


@dataclass
class FetchEvent:
    """One fetch-phase activity: a source access, a listing, a per-file
    decision, or a failure. ``step`` is a short machine tag (e.g.
    'source_scan', 'list_files', 'download', 'filter_excluded',
    'extract_failed'); ``message`` is the human-readable detail; ``status`` is
    'success' | 'error' | 'skipped'."""

    step: str
    message: str
    status: str = "success"


_fetch_events: ContextVar[list[FetchEvent] | None] = ContextVar(
    "ingestion_fetch_events", default=None
)


@dataclass
class _FetchEventScope:
    events: list[FetchEvent] = field(default_factory=list)
    _token: object | None = None

    def __enter__(self) -> list[FetchEvent]:
        self._token = _fetch_events.set(self.events)
        return self.events

    def __exit__(self, *exc: object) -> None:
        if self._token is not None:
            _fetch_events.reset(self._token)  # type: ignore[arg-type]


def collect_fetch_events() -> _FetchEventScope:
    """Context manager: install a fresh collector and return the list the
    fetchers will append to. Drain it after the `async for` over the fetcher."""
    return _FetchEventScope()


def fetch_event(step: str, message: str, *, status: str = "success") -> None:
    """Record a fetch-phase event into the active collector, if one is
    installed. A no-op outside a collect_fetch_events() scope, so fetchers
    called from contexts that don't log (tests, ad-hoc) stay unaffected."""
    sink = _fetch_events.get()
    if sink is not None:
        sink.append(FetchEvent(step=step, message=message, status=status))
