"""Background alert monitor.

Every :data:`CHECK_INTERVAL_SECONDS` it evaluates the admin-configured
notification settings (Config & Settings → Settings → Notifications), the
master switch for all system messaging:

* **Per-agent thresholds** — max tokens in, max tokens out (per turn) and
  average turn latency, measured over the current calendar period selected
  by the settings' ``interval`` (day / week / month).
* **Failed pipelines** — Prefect flow runs that entered FAILED/CRASHED.

Every notification is persisted as a row in ``app.system_message`` (the bell
drawer feed) and mailed to the configured receivers. Deduplication lives in
that table's unique ``dedupe_key``, so the cooldown of an event is *forever*:

* a threshold key embeds the measurement period (e.g.
  ``threshold:<ws>:max_tokens_in:2026-07-14``), so a metric + event type
  combo re-notifies only when the **next** measurement period is still above
  threshold;
* a pipeline key embeds the run id, so one failed run notifies exactly once.

Alerting is entirely best-effort: any error in a cycle is logged and the
loop keeps running. Because dedupe is in the database it survives restarts.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.logger import get_logger

logger = get_logger("CORE/ALERTS")

CHECK_INTERVAL_SECONDS = 300
# Ignore pipeline failures older than this when the monitor first sees them
# (e.g. after the table is introduced) — no replaying ancient history.
PIPELINE_LOOKBACK_HOURS = 24
_FAILED_STATES = ("FAILED", "CRASHED")

_task: asyncio.Task | None = None


def _utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


def _period(interval: str, now: datetime) -> tuple[datetime, str]:
    """Start + stable label of the current measurement period (UTC).
    The label goes into the dedupe key: one notification per period, and the
    next period only re-notifies if its own measurement still breaches."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if interval == "week":
        start = day - timedelta(days=day.weekday())
        iso = now.isocalendar()
        return start, f"{iso.year}-W{iso.week:02d}"
    if interval == "month":
        return day.replace(day=1), f"{now.year:04d}-{now.month:02d}"
    return day, day.strftime("%Y-%m-%d")


async def _send_alert(receivers: list[str], subject: str, body: str) -> None:
    from app.core.mailer import MailerError, send_mail

    for receiver in receivers:
        try:
            await send_mail(receiver, subject, body)
        except MailerError as exc:
            logger.log(f"alert mail to {receiver} failed: {exc}", level="warning")


async def _check_thresholds(
    db, receivers: list[str], thresholds: list, interval: str,
) -> None:
    from app.orm.models.conversation import Thread, ThreadStats
    from app.orm.models.workspace import Workspace
    from app.routers.v1.system.service import create_system_message_if_new

    now = _utcnow()
    period_start, period_label = _period(interval, now)
    for t in thresholds:
        if t.max_tokens_in is None and t.max_tokens_out is None and t.avg_latency_ms is None:
            continue
        ws_id = t.workspace_id
        row = (
            await db.execute(
                select(
                    func.count(ThreadStats.id),
                    func.max(ThreadStats.tokens_in),
                    func.max(ThreadStats.tokens_out),
                    func.avg(ThreadStats.elapsed_ms),
                )
                .join(Thread, Thread.id == ThreadStats.thread_id)
                .where(
                    Thread.workspace_id == ws_id,
                    ThreadStats.created_at >= period_start.replace(tzinfo=None),
                )
            )
        ).one()
        turns = int(row[0])
        max_in, max_out, avg_latency = row[1], row[2], row[3]
        if turns == 0:
            continue

        ws = (
            await db.execute(select(Workspace.name).where(Workspace.id == ws_id))
        ).scalar_one_or_none()
        ws_name = ws or str(ws_id)

        breaches: list[tuple[str, str]] = []
        if t.max_tokens_in is not None and max_in is not None and int(max_in) > t.max_tokens_in:
            breaches.append((
                "max_tokens_in",
                f"max tokens in per turn {int(max_in)} > threshold {t.max_tokens_in}",
            ))
        if t.max_tokens_out is not None and max_out is not None and int(max_out) > t.max_tokens_out:
            breaches.append((
                "max_tokens_out",
                f"max tokens out per turn {int(max_out)} > threshold {t.max_tokens_out}",
            ))
        if (
            t.avg_latency_ms is not None
            and avg_latency is not None
            and float(avg_latency) > t.avg_latency_ms
        ):
            breaches.append((
                "avg_latency_ms",
                f"average latency {float(avg_latency):.0f} ms > threshold {t.avg_latency_ms} ms",
            ))

        for metric, detail in breaches:
            body = (
                f"Agent: {ws_name}\n"
                f"Metric: {detail}\n"
                f"Measurement period: current {interval} "
                f"({period_label}, {turns} turn(s) so far).\n\n"
                "Thresholds are configured under Config & Settings → Settings → "
                "Notifications."
            )
            created = await create_system_message_if_new(
                db,
                dedupe_key=f"threshold:{ws_id}:{metric}:{period_label}",
                event_type="threshold",
                metric=metric,
                workspace_id=ws_id if isinstance(ws_id, uuid.UUID) else uuid.UUID(str(ws_id)),
                level="warning",
                title=f"{ws_name}: {metric} threshold exceeded",
                body=body,
            )
            if not created:
                continue
            logger.log(f"alert: {ws_name} {detail}")
            await _send_alert(
                receivers,
                f"[Vantage alert] {ws_name}: {metric} threshold exceeded",
                body,
            )


async def _check_failed_pipelines(db, receivers: list[str]) -> None:
    from app.routers.v1.prefect.service import list_prefect_flow_runs
    from app.routers.v1.system.service import create_system_message_if_new

    runs = await list_prefect_flow_runs(
        db, limit=25, state_types=list(_FAILED_STATES),
    )
    cutoff = _utcnow() - timedelta(hours=PIPELINE_LOOKBACK_HOURS)
    for run in runs:
        stamp = run.start_time or run.created
        if stamp is not None and stamp.replace(tzinfo=timezone.utc) < cutoff:
            continue  # old failure; skip quietly (dedupe would catch known ones anyway)
        name = run.flow_name or run.name or str(run.id)
        body = (
            f"Pipeline: {name}\n"
            f"State: {run.state_name or run.state_type}\n"
            f"Run id: {run.id}\n"
            f"Started: {run.start_time or run.created or 'unknown'}\n\n"
            "See Pipelines in the console for run details."
        )
        created = await create_system_message_if_new(
            db,
            dedupe_key=f"pipeline:{run.id}",
            event_type="pipeline",
            level="error",
            title=f"Pipeline failed: {name}",
            body=body,
        )
        if not created:
            continue
        logger.log(f"alert: pipeline failed: {name} ({run.state_type})")
        await _send_alert(receivers, f"[Vantage alert] Pipeline failed: {name}", body)


async def _check_once() -> None:
    from app.core.database import AsyncSessionLocal
    from app.routers.v1.system.service import get_notification_settings

    async with AsyncSessionLocal() as db:
        settings = await get_notification_settings(db)
        # Notification settings are the master for all messaging: without
        # receivers nothing is generated — no mails, no drawer messages.
        if not settings.receivers:
            return
        receivers = [str(r) for r in settings.receivers]
        await _check_thresholds(db, receivers, settings.thresholds, settings.interval)
        await _check_failed_pipelines(db, receivers)


async def _run_loop() -> None:
    logger.log(f"alert monitor started (every {CHECK_INTERVAL_SECONDS}s)")
    while True:
        try:
            await _check_once()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 — the monitor must survive anything
            logger.log(f"alert cycle failed: {exc!r}", level="warning")
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)


def start_alert_monitor() -> None:
    """Called from the (async) lifespan, so a running loop is guaranteed."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(_run_loop())


async def stop_alert_monitor() -> None:
    global _task
    if _task is not None:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
