"""MLflow config-experiment models.

An ``Experiment`` lets an admin compare workspace-config variants for a single
workspace. Each ``ExperimentTrial`` is one config variant; running the
experiment executes every trial against the ``ExperimentQuestion`` eval set,
scores each answer with an LLM judge, and records one
``ExperimentTrialResult`` per (trial, question). The admin then picks a
champion trial and actualizes its snapshotted config onto the live workspace.

All trial configs are snapshotted in full on the trial row — the feature never
relies on the (currently in-place) ``workspace_config`` version chain.

Schema: ``app`` (config/definition data, alongside ``workspace_config``).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Experiment(Base):
    __tablename__ = "experiment"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # draft | running | completed | failed | actualized
    status: Mapped[str] = mapped_column(String(32), server_default="draft", nullable=False)
    # Snapshot of the live workspace config at creation time (the control).
    baseline_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Full live-workspace state (config, prompt links, skill links, builder
    # layout) captured at actualize time, so "restore base config" can undo
    # an actualize exactly. Cleared when consumed by a restore.
    pre_actualize_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # LLM provider used by the judge; NULL → fall back to the workspace default.
    judge_provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # MLflow experiment created for this run: vantage/experiment/{id}.
    mlflow_experiment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    champion_trial_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=True
    )


class ExperimentQuestion(Base):
    __tablename__ = "experiment_question"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    experiment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # Optional gold answer; its presence enables the judge's correctness score.
    reference_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    ord: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ExperimentTrial(Base):
    __tablename__ = "experiment_trial"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    experiment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_baseline: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    # Full workspace config for this trial — injected verbatim as the runtime
    # override. Self-contained so it never depends on the version chain.
    workspace_config_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    # Phase 2 (ingestion variants): {ingestion_id: config_patch}.
    ingestion_overrides: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Phase 2 cleanup tracking: {ingestion_id: scratch_collection_id}.
    scratch_collections: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # pending | ingesting | running | scored | failed
    status: Mapped[str] = mapped_column(String(32), server_default="pending", nullable=False)
    mlflow_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Denormalized trial-level aggregates (means over the eval set) so the
    # comparison table needs no MLflow round-trip.
    avg_faithfulness: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_relevance: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_correctness: Mapped[float | None] = mapped_column(Float, nullable=True)
    composite_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tokens_in: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tokens_out: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_elapsed_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tool_calls: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Agent-mode efficiency (#3a): avg agent-loop iterations (turns) and a
    # composite that rewards quality achieved with fewer turns/tokens.
    avg_iterations: Mapped[float | None] = mapped_column(Float, nullable=True)
    efficiency_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Tool-trajectory judging (#3b): means over questions that called tools.
    avg_tool_selection: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tool_arguments: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tool_efficiency: Mapped[float | None] = mapped_column(Float, nullable=True)
    trajectory_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=True
    )


class ExperimentTrialResult(Base):
    __tablename__ = "experiment_trial_result"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    trial_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    question_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    answer: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    enhanced_query: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Judge scores (0..1); correctness is NULL when no reference answer.
    faithfulness: Mapped[float | None] = mapped_column(Float, nullable=True)
    relevance: Mapped[float | None] = mapped_column(Float, nullable=True)
    correctness: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    judge_raw: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Tool-trajectory judge scores (#3b); NULL when the turn made no tool calls.
    tool_selection: Mapped[float | None] = mapped_column(Float, nullable=True)
    tool_arguments: Mapped[float | None] = mapped_column(Float, nullable=True)
    tool_efficiency: Mapped[float | None] = mapped_column(Float, nullable=True)
    trajectory_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Operational metrics copied from the run's ThreadStats row.
    tokens_in: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tool_calls: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # Agent-loop iterations (turns) for this answer — from AgentResult.iterations.
    iterations: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    retrieval_hits: Mapped[int] = mapped_column(Integer, server_default="0", nullable=False)
    thread_stats_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    mlflow_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

class ExperimentThread(Base):
    __tablename__ = "experiment_thread"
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


class ExperimentThreadMessage(Base):
    """Structured message log for agentic threads.

    Each row is one element of the OpenAI-style message sequence: a user turn,
    an assistant turn (optionally carrying tool_calls), or a tool result. The
    ``turn_ord`` column preserves order within a single agent run; the whole
    thread's sequence is ``ORDER BY created_at, turn_ord``.
    """

    __tablename__ = "experiment_thread_message"
    __table_args__ = {"schema": "runtime"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    thread_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # user|assistant|tool|system
    content: Mapped[str] = mapped_column(Text, nullable=True, server_default="")
    content_enhanced: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_calls: Mapped[list | None] = mapped_column(JSON, nullable=True)
    tool_call_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    llm_provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    turn_ord: Mapped[int] = mapped_column(BigInteger, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp(), nullable=False
    )

