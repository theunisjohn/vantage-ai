import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import get_current_user, require_minimum_role
from ....core.database import get_app_db
from ....orm.pydantic.system import (
    AppLogPage,
    NotificationSettings,
    SmtpSettingsResponse,
    SystemMessageResponse,
    UpdateSmtpSettingsRequest,
)
from .service import (
    dismiss_system_message,
    get_notification_settings,
    get_smtp_settings,
    list_data_connector_registry,
    list_llm_provider_registry,
    list_system_messages,
    query_app_logs,
    update_notification_settings,
    update_smtp_settings,
)

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/registry/llm-providers")
async def registry_llm_providers(
    current_user: dict = Depends(require_minimum_role(2)),
):
    return list_llm_provider_registry()


@router.get("/registry/data-connectors")
async def registry_data_connectors(
    current_user: dict = Depends(require_minimum_role(2)),
):
    return list_data_connector_registry()


@router.get("/settings/smtp", response_model=SmtpSettingsResponse)
async def get_smtp_settings_endpoint(
    current_user: dict = Depends(require_minimum_role(1)),
):
    return get_smtp_settings()


@router.put("/settings/smtp", response_model=SmtpSettingsResponse)
async def update_smtp_settings_endpoint(
    body: UpdateSmtpSettingsRequest,
    current_user: dict = Depends(require_minimum_role(1)),
):
    """Store SMTP server + credentials in the encrypted vault. An empty
    password keeps the currently stored one."""
    return update_smtp_settings(body)


@router.get("/settings/notifications", response_model=NotificationSettings)
async def get_notification_settings_endpoint(
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_notification_settings(db)


@router.put("/settings/notifications", response_model=NotificationSettings)
async def update_notification_settings_endpoint(
    body: NotificationSettings,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    """Alert receivers + per-agent token/latency thresholds. The background
    monitor (app/core/alerts.py) evaluates these and mails the receivers."""
    return await update_notification_settings(db, body)


@router.get("/messages", response_model=list[SystemMessageResponse])
async def list_system_messages_endpoint(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    """Bell-drawer feed: undismissed system messages, newest first. Any
    authenticated user may call this; only admins and configured receiver
    emails get rows back — everyone else sees an empty drawer."""
    return await list_system_messages(db, current_user)


@router.post("/messages/{message_id}/dismiss", status_code=204)
async def dismiss_system_message_endpoint(
    message_id: uuid.UUID,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    """Hide one message from the calling user's drawer (per-user, idempotent)."""
    await dismiss_system_message(db, current_user, message_id)


@router.get("/logs", response_model=AppLogPage)
async def list_app_logs_endpoint(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    level: str | None = None,
    search: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    """Paged view over runtime.app_log, newest first. ``level`` matches
    exactly (case-insensitive), ``search`` is a substring match on the
    message, and the created_* bounds are inclusive ISO datetimes."""
    return await query_app_logs(
        db,
        page=page,
        page_size=page_size,
        level=level,
        search=search,
        created_from=created_from,
        created_to=created_to,
    )
