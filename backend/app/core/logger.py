import asyncio
import json
from datetime import UTC, datetime
from typing import Any

from .config import get_settings


_VALID_LEVELS = ("info", "warning", "error")


class AppLogger:
    def __init__(self, source: str = "app") -> None:
        self.source = source

    def child(self, source: str) -> "AppLogger":
        return AppLogger(source=source)

    def log(
        self,
        message: Any,
        *,
        level: str = "info",
        document_id: Any = None,
        run_id: Any = None,
        workspace_id: Any = None,
        thread_id: Any = None,
        chat_id: Any = None,
        data_source_id: Any = None,
        ingestion_id: Any = None,
        experiment_id: Any = None,
        user_id: Any = None,
        **context: Any,
    ) -> None:
        """Emit a log line. ``level`` is one of info/warning/error and is
        used by the database sink (and the admin dashboard alert widget)
        to filter rows. Console output prints the level inline.

        The remaining keyword args are optional **link fields** — pass the id
        of whatever the line concerns and it lands in a dedicated, indexable
        column of ``runtime.app_log`` so the line can later be joined back to
        that entity. ``chat_id`` is an alias for ``thread_id`` (a chat is a
        thread in this app). Anything else passed as ``**context`` is folded
        into the row's ``context`` JSONB bag. All of this is opt-in: callers
        that pass nothing keep the old behaviour and leave the columns NULL."""
        settings = get_settings()
        if not settings.app_logger.enabled:
            return

        lvl = level if level in _VALID_LEVELS else "info"
        rendered_message = self._render_message(message)

        # Always emit to console — both modes benefit from operator-visible
        # output. The DB sink is best-effort; on failure we still get the
        # console line.
        self._log_to_console(rendered_message, lvl)

        if settings.app_logger.output == "database":
            # A chat is a thread; accept either word, thread_id wins if both set.
            links = {
                "document_id": document_id,
                "run_id": run_id,
                "workspace_id": workspace_id,
                "thread_id": thread_id or chat_id,
                "data_source_id": data_source_id,
                "ingestion_id": ingestion_id,
                "experiment_id": experiment_id,
                "user_id": user_id,
            }
            links = {k: v for k, v in links.items() if v is not None}
            ctx = {k: v for k, v in context.items() if v is not None} or None
            self._log_to_database(rendered_message, lvl, links=links, context=ctx)

    def _log_to_console(self, message: str, level: str) -> None:
        timestamp = datetime.now(UTC).isoformat()
        print(
            f"[VANTAGE][{self.source}][{level.upper()}][{timestamp}] {message}",
            flush=True,
        )

    def _log_to_database(
        self,
        message: str,
        level: str,
        *,
        links: dict[str, Any],
        context: dict[str, Any] | None,
    ) -> None:
        """Fire-and-forget insert into ``runtime.app_log``. The logger is
        called from synchronous code paths (e.g. retriever loops), so when a
        running event loop is available we schedule the insert as a task;
        otherwise we silently drop the DB row (console output still went
        through). Any insert error is swallowed — logging must never break
        the caller's flow."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(
            _emit_event(self.source, level, message, links=links, context=context)
        )

    def _render_message(self, message: Any) -> str:
        if isinstance(message, str):
            return message
        if isinstance(message, (dict, list, tuple)):
            return json.dumps(message, default=str, sort_keys=True)
        return str(message)


async def _emit_event(
    source: str,
    level: str,
    message: str,
    *,
    links: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> None:
    """Insert an AppLog row in a short-lived session. Lives at module scope
    so the task survives the calling logger instance going out of scope. All
    failures are swallowed — DB unavailability mustn't break callers."""
    try:
        # Lazy imports so the logger module stays import-safe before the ORM
        # is wired up (e.g. during early startup logging).
        from .database import AsyncSessionLocal
        from ..orm.repository import database as repo

        async with AsyncSessionLocal() as session:
            await repo.insert_app_log(
                session,
                source=source,
                level=level,
                message=message,
                context=context,
                **(links or {}),
            )
            await session.commit()
    except Exception:  # noqa: BLE001 — best-effort sink
        pass


def get_logger(source: str = "app") -> AppLogger:
    return AppLogger(source=source)


logger = AppLogger()
