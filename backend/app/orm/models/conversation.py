import uuid
from datetime import datetime

from sqlalchemy import JSON, BigInteger, DateTime, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Thread(Base):
    __tablename__ = "thread"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    last_used: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )
    last_used_llm_provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class ThreadMessage(Base):
    """Structured message log for agentic threads.

    Each row is one element of the OpenAI-style message sequence: a user turn,
    an assistant turn (optionally carrying tool_calls), or a tool result. The
    ``turn_ord`` column preserves order within a single agent run; the whole
    thread's sequence is ``ORDER BY created_at, turn_ord``.
    """

    __tablename__ = "thread_message"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # user|assistant|tool|system
    content: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    content_enhanced: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_calls: Mapped[list | None] = mapped_column(JSON, nullable=True)
    tool_call_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    llm_provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    turn_ord: Mapped[int] = mapped_column(BigInteger, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )


class ChatArtifact(Base):
    """A file in the consumer dashboard's "My Artifacts" area.

    One row per stored object: a toy-box tool output rendered to a file
    (humanizer/summarizer/visualizer/formatter) or the text extracted from a
    chat attachment. The payload itself lives in MinIO under ``object_key``
    (see app/core/object_store.py); this row carries what the artifact grid
    renders and the download endpoint needs.
    """

    __tablename__ = "chat_artifact"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    thread_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # Which surface produced the file: a toy-box tool id or 'attachment'.
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    object_key: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )


class ThreadStats(Base):
    """One row per query/answer pair in a thread — summary/extension of
    :class:`ThreadMessage` for analytics and observability.
    """

    __tablename__ = "thread_stats"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    assistant_message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    system_message: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    user_query: Mapped[str] = mapped_column(Text, nullable=False)
    user_query_enhanced: Mapped[str | None] = mapped_column(Text, nullable=True)
    assistant_answer: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    retrieval_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Routing decision made by app.agent.classifier — 'agent' or 'workflow'
    # when the query router is enabled, NULL when the classifier was not
    # consulted (router disabled). Distinct from retrieval_mode, which
    # records the retriever variant(s) actually used (rag / graph / tabular).
    retrieval_path: Mapped[str | None] = mapped_column(String(16), nullable=True)
    tool_calls: Mapped[list | None] = mapped_column(JSON, nullable=True)
    chunks_retrieved_vector: Mapped[list | None] = mapped_column(JSON, nullable=True)
    chunks_retrieved_bm25: Mapped[list | None] = mapped_column(JSON, nullable=True)
    llm_provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )
    user_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mlflow_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mlflow_experiment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # End-to-end turn elapsed time in milliseconds. Captured from the chat
    # path (agent loop or workflow) so dashboards never need to round-trip
    # MLflow once per row to read `vantage.elapsed_seconds`.
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
