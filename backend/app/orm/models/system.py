import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class SystemConfig(Base):
    """Small key→JSON store for app-wide runtime settings that admins edit in
    the UI (e.g. the ``notifications`` alert config). Not for secrets — those
    belong in the encrypted vault."""

    __tablename__ = "system_config"
    __table_args__ = {"schema": "app"}

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class SystemMessage(Base):
    """One persisted notification (system message), the single source for the
    bell drawer and the outbound alert mails.

    Rows are produced by the alert monitor (``app/core/alerts.py``) for
    threshold breaches and failed pipeline runs. ``dedupe_key`` is unique and
    encodes the event identity — e.g. ``threshold:<ws>:<metric>:<period>`` or
    ``pipeline:<run_id>`` — so an event is notified exactly once, forever;
    a still-breaching metric only re-notifies in the *next* measurement
    period because that yields a new key.
    """

    __tablename__ = "system_message"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    # 'threshold' | 'pipeline'
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # For threshold events: 'max_tokens_in' | 'max_tokens_out' | 'avg_latency_ms'
    metric: Mapped[str | None] = mapped_column(String(32), nullable=True)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False, server_default="warning")
    title: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SystemMessageDismissal(Base):
    """Per-user dismissal of a system message: dismissing hides the message
    from that user's drawer only — other receivers/admins keep seeing it."""

    __tablename__ = "system_message_dismissal"
    __table_args__ = {"schema": "app"}

    message_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SystemEvent(Base):
    """Persistent log sink for operationally-interesting events.

    Populated by ``AppLogger`` when ``settings.app_logger.output == "database"``
    and read by the admin dashboard alert widget. Schema is intentionally
    minimal — this is a small fire-and-forget surface, not a structured event
    bus. Use ``source`` to scope by subsystem (e.g. ``MLFLOW/TRACER``) and
    ``level`` to gate visibility (``info`` rows are typically excluded from
    alert lists).
    """

    __tablename__ = "system_event"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
