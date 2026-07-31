import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class SmtpSettingsResponse(BaseModel):
    """SMTP config as shown to admins — the password itself never leaves the
    vault, only whether one is set."""
    host: str
    port: int
    username: str
    use_tls: bool
    from_address: str
    has_password: bool


class UpdateSmtpSettingsRequest(BaseModel):
    host: str = ""
    port: int = Field(default=587, ge=1, le=65535)
    username: str = ""
    # None/empty keeps the currently stored password.
    password: str | None = None
    use_tls: bool = True
    from_address: str = ""


NotificationInterval = Literal["day", "week", "month"]


class AgentThreshold(BaseModel):
    """Alert thresholds for one agent (workspace). A blank value means that
    metric isn't monitored for this agent. Metrics are evaluated over the
    current calendar period selected by ``NotificationSettings.interval``
    (see app/core/alerts.py)."""
    workspace_id: uuid.UUID
    # Maximum tokens received in a single turn.
    max_tokens_in: int | None = Field(default=None, ge=1)
    # Maximum tokens produced in a single turn.
    max_tokens_out: int | None = Field(default=None, ge=1)
    # Average turn latency in milliseconds.
    avg_latency_ms: int | None = Field(default=None, ge=1)


class NotificationSettings(BaseModel):
    """Alerting config stored under the ``notifications`` system-config key —
    the master switch for all messaging (threshold breaches + pipeline
    outcomes). Breaches are persisted as system messages (bell drawer) and
    mailed to ``receivers`` via the SMTP settings; no receivers = messaging
    off. ``interval`` is the calendar period over which thresholds are
    measured; each period yields at most one notification per metric/agent."""
    receivers: list[EmailStr] = []
    interval: NotificationInterval = "day"
    thresholds: list[AgentThreshold] = []


class SystemMessageResponse(BaseModel):
    """One row of the bell drawer."""
    id: uuid.UUID
    event_type: str
    metric: str | None
    workspace_id: uuid.UUID | None
    level: str
    title: str
    body: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AppLogEntry(BaseModel):
    id: uuid.UUID
    source: str
    level: str
    message: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AppLogPage(BaseModel):
    items: list[AppLogEntry]
    total: int
    page: int
    page_size: int
