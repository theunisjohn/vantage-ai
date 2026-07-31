import json
import uuid
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.secrets_vault import get_secret, set_secret, set_secrets
from ....orm.models.documents import AppLog
from ....orm.models.system import (
    SystemConfig,
    SystemMessage,
    SystemMessageDismissal,
)
from ....orm.pydantic.system import (
    AppLogEntry,
    AppLogPage,
    NotificationSettings,
    SmtpSettingsResponse,
    SystemMessageResponse,
    UpdateSmtpSettingsRequest,
)


def _config_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "config"


@lru_cache(maxsize=1)
def _load_llm_provider_registry() -> list[dict[str, Any]]:
    path = _config_dir() / "llm_providers_registry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("providers", [])


@lru_cache(maxsize=1)
def _load_data_connector_registry() -> list[dict[str, Any]]:
    path = _config_dir() / "data_connector_registry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("connectors", [])


def list_llm_provider_registry() -> list[dict[str, Any]]:
    return _load_llm_provider_registry()


def list_data_connector_registry() -> list[dict[str, Any]]:
    return _load_data_connector_registry()


# ---------------------------------------------------------------------------
# SMTP settings — stored in the encrypted secrets vault under smtp.* keys.
# The password is write-only: responses only say whether one exists.
# ---------------------------------------------------------------------------

def get_smtp_settings() -> SmtpSettingsResponse:
    try:
        return SmtpSettingsResponse(
            host=str(get_secret("smtp.host", "") or ""),
            port=int(get_secret("smtp.port", 587) or 587),
            username=str(get_secret("smtp.username", "") or ""),
            use_tls=bool(get_secret("smtp.use_tls", True)),
            from_address=str(get_secret("smtp.from_address", "") or ""),
            has_password=bool(get_secret("smtp.password")),
        )
    except Exception as exc:  # noqa: BLE001 — vault unreadable
        raise HTTPException(
            status_code=500, detail=f"Could not read SMTP settings: {exc}",
        ) from exc


def update_smtp_settings(body: UpdateSmtpSettingsRequest) -> SmtpSettingsResponse:
    try:
        set_secrets({
            "smtp.host": body.host.strip(),
            "smtp.port": int(body.port),
            "smtp.username": body.username.strip(),
            "smtp.use_tls": bool(body.use_tls),
            "smtp.from_address": body.from_address.strip(),
        })
        if body.password:
            set_secret("smtp.password", body.password)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 — vault unwritable
        raise HTTPException(
            status_code=500, detail=f"Could not save SMTP settings: {exc}",
        ) from exc
    return get_smtp_settings()


# ---------------------------------------------------------------------------
# Notification settings — app.system_config['notifications']
# ---------------------------------------------------------------------------

NOTIFICATIONS_KEY = "notifications"


async def get_system_config_value(db: AsyncSession, key: str) -> dict[str, Any]:
    row = (
        await db.execute(select(SystemConfig).where(SystemConfig.key == key))
    ).scalar_one_or_none()
    return dict(row.value or {}) if row is not None else {}


async def set_system_config_value(
    db: AsyncSession, key: str, value: dict[str, Any],
) -> None:
    row = (
        await db.execute(select(SystemConfig).where(SystemConfig.key == key))
    ).scalar_one_or_none()
    if row is None:
        db.add(SystemConfig(key=key, value=value))
    else:
        row.value = value
    await db.commit()


async def get_notification_settings(db: AsyncSession) -> NotificationSettings:
    raw = await get_system_config_value(db, NOTIFICATIONS_KEY)
    try:
        return NotificationSettings.model_validate(raw)
    except Exception:  # noqa: BLE001 — stale/hand-edited config never 500s
        return NotificationSettings()


async def update_notification_settings(
    db: AsyncSession, body: NotificationSettings,
) -> NotificationSettings:
    # One threshold row per workspace; drop rows with no thresholds set so
    # the stored config only carries agents that are actually monitored.
    seen: dict[str, dict[str, Any]] = {}
    for t in body.thresholds:
        if t.max_tokens_in is None and t.max_tokens_out is None and t.avg_latency_ms is None:
            continue
        seen[str(t.workspace_id)] = {
            "workspace_id": str(t.workspace_id),
            "max_tokens_in": t.max_tokens_in,
            "max_tokens_out": t.max_tokens_out,
            "avg_latency_ms": t.avg_latency_ms,
        }
    payload = {
        "receivers": sorted({str(r).strip().lower() for r in body.receivers}),
        "interval": body.interval,
        "thresholds": list(seen.values()),
    }
    await set_system_config_value(db, NOTIFICATIONS_KEY, payload)
    return await get_notification_settings(db)


# ---------------------------------------------------------------------------
# System messages — app.system_message, the persisted feed behind the bell
# drawer. Visibility: admins (clearance <= 1 / root) and users whose email is
# a configured receiver; everyone else gets an empty drawer.
# ---------------------------------------------------------------------------

SYSTEM_MESSAGE_LIMIT = 100


def _can_see_messages(current_user: dict, receivers: list[str]) -> bool:
    if current_user.get("is_root"):
        return True
    clearance = current_user.get("clearance_level")
    if clearance is not None and int(clearance) <= 1:
        return True
    email = str(current_user.get("email") or "").strip().lower()
    return bool(email) and email in receivers


async def list_system_messages(
    db: AsyncSession, current_user: dict,
) -> list[SystemMessageResponse]:
    """Undismissed messages for this user, newest first — empty list when the
    user is neither an admin nor a configured receiver."""
    settings = await get_notification_settings(db)
    if not _can_see_messages(current_user, [str(r) for r in settings.receivers]):
        return []
    user_id = uuid.UUID(str(current_user["sub"]))
    dismissed = (
        select(SystemMessageDismissal.message_id)
        .where(SystemMessageDismissal.user_id == user_id)
    )
    rows = (
        await db.execute(
            select(SystemMessage)
            .where(SystemMessage.id.not_in(dismissed))
            .order_by(SystemMessage.created_at.desc())
            .limit(SYSTEM_MESSAGE_LIMIT)
        )
    ).scalars().all()
    return [SystemMessageResponse.model_validate(row) for row in rows]


async def dismiss_system_message(
    db: AsyncSession, current_user: dict, message_id: uuid.UUID,
) -> None:
    """Hide one message from this user's drawer. Idempotent."""
    exists = (
        await db.execute(select(SystemMessage.id).where(SystemMessage.id == message_id))
    ).scalar_one_or_none()
    if exists is None:
        raise HTTPException(status_code=404, detail="System message not found.")
    user_id = uuid.UUID(str(current_user["sub"]))
    db.add(SystemMessageDismissal(message_id=message_id, user_id=user_id))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()  # already dismissed — fine


async def create_system_message_if_new(
    db: AsyncSession,
    *,
    dedupe_key: str,
    event_type: str,
    title: str,
    body: str,
    level: str = "warning",
    metric: str | None = None,
    workspace_id: uuid.UUID | None = None,
) -> bool:
    """Insert a system message unless its ``dedupe_key`` already exists.
    Returns True when a new message was created (→ caller sends the mails).
    The unique key is what makes the notification cooldown 'forever'."""
    existing = (
        await db.execute(
            select(SystemMessage.id).where(SystemMessage.dedupe_key == dedupe_key)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return False
    db.add(
        SystemMessage(
            dedupe_key=dedupe_key,
            event_type=event_type,
            metric=metric,
            workspace_id=workspace_id,
            level=level,
            title=title,
            body=body,
        )
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()  # raced with another writer — treat as duplicate
        return False
    return True


# ---------------------------------------------------------------------------
# Application log — paged grid over runtime.app_log
# ---------------------------------------------------------------------------

async def query_app_logs(
    db: AsyncSession,
    *,
    page: int,
    page_size: int,
    level: str | None,
    search: str | None,
    created_from: datetime | None,
    created_to: datetime | None,
) -> AppLogPage:
    stmt = select(AppLog)
    if level:
        stmt = stmt.where(func.lower(AppLog.level) == level.strip().lower())
    if search and search.strip():
        stmt = stmt.where(AppLog.message.ilike(f"%{search.strip()}%"))
    if created_from:
        stmt = stmt.where(AppLog.created_at >= created_from)
    if created_to:
        stmt = stmt.where(AppLog.created_at <= created_to)

    total = (
        await db.execute(select(func.count()).select_from(stmt.subquery()))
    ).scalar_one()

    rows = (
        await db.execute(
            stmt.order_by(AppLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()

    return AppLogPage(
        items=[AppLogEntry.model_validate(row) for row in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )
