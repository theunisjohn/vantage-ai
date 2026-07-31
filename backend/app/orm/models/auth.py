import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Enum, ForeignKey, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .documents import Classification

# Account lifecycle. 'invited' → the user exists but hasn't opened their
# invite link; 'accepted' → they set a password and await admin activation;
# 'active' → may log in; 'blocked' → locked out. Only 'active' authenticates.
USER_STATUSES = ("invited", "accepted", "active", "blocked")


class User(Base):
    __tablename__ = "user"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), server_default=text("'active'"), nullable=False
    )
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The login identifier: stored lowercased, unique via a lower(email)
    # index installed at startup (see app.main). Any domain is accepted.
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Pending invite: sha256 of the one-time invite token + its expiry.
    # Cleared when the invite is accepted.
    invite_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Pending password reset: sha256 of the one-time reset token + its
    # expiry. Cleared when the reset is used or superseded.
    reset_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    reset_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Last chosen UI preferences ({theme, mode, consumer_style}); reapplied
    # at login so the look follows the user across browsers.
    ui_prefs: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_root: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    # Programmatic API access. ``allow_api`` gates whether this user may use the
    # public /api/<slug> surface; ``api_key_hash`` is the sha256 of the raw key
    # (the raw value is shown once at generation and never stored); ``api_key_prefix``
    # is a non-secret label for display in the admin UI.
    allow_api: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    api_key_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, unique=True, index=True
    )
    api_key_prefix: Mapped[str | None] = mapped_column(String(16), nullable=True)


class Group(Base):
    __tablename__ = "group"
    __table_args__ = (
        UniqueConstraint("name", name="groups_name_key"),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )
    is_fixed: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    classification_level: Mapped[Classification] = mapped_column(
        Enum(Classification, name="classification", schema="runtime", create_type=False),
        nullable=False,
        server_default=text("'UNCLASSIFIED'"),
    )
    parent_group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class Role(Base):
    __tablename__ = "role"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    clearance_level : Mapped[int] = mapped_column(nullable=False)
    role_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_description: Mapped[str | None] = mapped_column(String(255), nullable=True)


class UserGroup(Base):
    __tablename__ = "user_group"
    __table_args__ = {"schema": "app"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.user.id", name="users_groups_user_id_fkey", ondelete="CASCADE"),
        primary_key=True,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.group.id", name="users_groups_group_id_fkey", ondelete="CASCADE"),
        primary_key=True,
    )


class RoleGroup(Base):
    __tablename__ = "role_group"
    __table_args__ = {"schema": "app"}

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.role.id", name="fk_app_role_group_role_id"),
        primary_key=True,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.group.id", name="fk_app_role_group_group_id"),
        primary_key=True,
    )


class RefreshToken(Base):
    __tablename__ = "refresh_token"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.user.id", name="fk_refresh_token_user_id", ondelete="CASCADE"),
        nullable=False,
    )
    jti: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.current_timestamp(), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_jti: Mapped[str | None] = mapped_column(String(64), nullable=True)