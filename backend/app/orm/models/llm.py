import uuid
from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class EmbeddingProvider(Base):
    __tablename__ = "embedding_provider"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    is_activated: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    llm_type: Mapped[str] = mapped_column(
        String(32), server_default="embedding", nullable=False
    )
    is_default: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    # Fixed providers are part of the system setup (e.g. the provider the
    # RAG store was dimensioned against) and cannot be deleted via the API.
    is_fixed: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class LlmProvider(Base):
    __tablename__ = "llm_provider"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    is_activated: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    llm_type: Mapped[str] = mapped_column(
        String(32), server_default="completion", nullable=False
    )
    is_default: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class RoleLlmProvider(Base):
    __tablename__ = "role_llm_provider"
    __table_args__ = {"schema": "app"}

    role_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    llm_provider_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)


class PromptStore(Base):
    __tablename__ = "prompt_store"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    domain: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)

