import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    DateTime,
    Enum,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSON, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Classification(str, enum.Enum):
    UNCLASSIFIED = "UNCLASSIFIED"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"
    SECRET = "SECRET"
    TOP_SECRET = "TOP_SECRET"


_classification_enum = Enum(
    Classification,
    name="classification",
    schema="runtime",
    create_type=True,
)


class DocumentCollection(Base):
    __tablename__ = "document_collections"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    collection_name: Mapped[str] = mapped_column(String(255), nullable=False)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    collection: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    data_source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    source_uri: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    classification: Mapped[Classification] = mapped_column(
        _classification_enum, nullable=False, server_default=text("'UNCLASSIFIED'")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    data_source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    section_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    classification: Mapped[Classification] = mapped_column(
        _classification_enum, nullable=False, server_default=text("'UNCLASSIFIED'")
    )
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # pgvector column — created via raw DDL (see rag/setup.py) because
    # SQLAlchemy's create_all cannot install the extension or size the
    # vector type dynamically. Queries use raw SQL with <-> / <=> operators.


class AccessLog(Base):
    __tablename__ = "access_log"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    security_group: Mapped[str] = mapped_column(Text, nullable=False)
    user_identity: Mapped[str] = mapped_column(Text, nullable=False)
    query_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunks_returned: Mapped[list | None] = mapped_column(ARRAY(UUID(as_uuid=True)), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class IngestionLog(Base):
    __tablename__ = "ingestion_log"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    # Nullable: fetch-phase events (data source access, directory listing, file
    # downloads) happen before any Document exists, so they carry no document_id.
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Run identity — links every step row to a single ingestion run executed
    # by Prefect. run_id is Prefect's flow_run_id when available, else a UUID
    # minted per orchestrator run. pipeline_id is the app.ingestion row driving
    # the run. workspace_id is the workspace that triggered it (a data source
    # can belong to several, so it's the launching one). All nullable so
    # manual/API triggers and legacy rows still log.
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    pipeline_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    pipeline: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'rag'")
    )
    step: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Free-form detail for the run timeline — the path scanned, file count,
    # filename downloaded, etc. Set mainly on fetch-phase rows; NULL otherwise.
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Step-specific detail: num_chunks is set only on step="chunk",
    # embedding_provider_id only on step="embed"; NULL on all other steps.
    num_chunks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    embedding_provider_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

class AppLog(Base):
    """Generic structured log sink — one row per operator-visible log line.

    Written by ``AppLogger`` when ``settings.app_logger.output == "database"``
    (console output still happens regardless). Keeps the free-form ``message``
    but also splits out dedicated, indexable **link columns** so a log line can
    be joined back to the entity it concerns (a document, ingestion run,
    workspace, chat thread, …). Callers opt in to populating those columns via
    keyword args on ``AppLogger.log``; unset links stay NULL. Anything without a
    dedicated column goes into the ``context`` JSONB bag.

    Retires ``app.system_event`` (which had only source/level/message).
    """

    __tablename__ = "app_log"
    __table_args__ = (
        Index("ix_app_log_created_at", "created_at"),
        Index("ix_app_log_run_id", "run_id"),
        Index("ix_app_log_workspace_id", "workspace_id"),
        Index("ix_app_log_document_id", "document_id"),
        Index("ix_app_log_thread_id", "thread_id"),
        {"schema": "runtime"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # Link fields — all nullable, populated opt-in by callers. See AppLogger.log.
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    thread_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    data_source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # The app.ingestion pipeline row driving a run (= pipeline_id in IngestionLog).
    ingestion_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    experiment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Overflow bag for any other ids/detail not worth a dedicated column.
    context: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GroupDocumentCollection(Base):
    __tablename__ = "group_document_collection"
    __table_args__ = {"schema": "app"}

    group_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    document_collection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True
    )