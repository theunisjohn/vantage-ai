"""Repository helpers for the MLflow config-experiment feature.

Kept separate from ``database.py`` so the experiment surface stays
self-contained. All functions take an :class:`AsyncSession` and follow the
same async ``select(...).where(...)`` style as the rest of the repo layer.
"""

import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.documents import Chunk
from ..models.experiment import (
    Experiment,
    ExperimentQuestion,
    ExperimentTrial,
    ExperimentTrialResult,
)


# ---------------------------------------------------------------------------
# Retrieved-chunk text (for the judge's faithfulness context)
# ---------------------------------------------------------------------------

async def get_chunks_content_by_ids(
    db: AsyncSession, chunk_ids: list[uuid.UUID],
) -> dict[uuid.UUID, str]:
    """Map chunk id → content for the given ids. The persisted ThreadStats
    retrieval trace stores only chunk ids/scores, so the judge re-fetches the
    actual text here to score faithfulness against what was retrieved."""
    if not chunk_ids:
        return {}
    rows = (await db.execute(
        select(Chunk.id, Chunk.content).where(Chunk.id.in_(chunk_ids))
    )).all()
    return {row[0]: row[1] for row in rows}


# ---------------------------------------------------------------------------
# Experiment
# ---------------------------------------------------------------------------

async def create_experiment(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    name: str,
    description: str | None,
    baseline_config: dict | None,
    judge_provider_id: uuid.UUID | None,
    created_by: uuid.UUID | None,
) -> Experiment:
    row = Experiment(
        workspace_id=workspace_id,
        name=name,
        description=description,
        baseline_config=baseline_config,
        judge_provider_id=judge_provider_id,
        created_by=created_by,
        status="draft",
    )
    db.add(row)
    await db.flush()
    return row


async def get_experiment(
    db: AsyncSession, experiment_id: uuid.UUID,
) -> Experiment | None:
    return (await db.execute(
        select(Experiment).where(Experiment.id == experiment_id)
    )).scalar_one_or_none()


async def list_experiments_for_workspace(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[Experiment]:
    return list((await db.execute(
        select(Experiment)
        .where(Experiment.workspace_id == workspace_id)
        .order_by(Experiment.created_at.desc())
    )).scalars().all())


async def list_all_experiments(db: AsyncSession) -> list[Experiment]:
    return list((await db.execute(
        select(Experiment).order_by(Experiment.created_at.desc())
    )).scalars().all())


async def update_experiment_status(
    db: AsyncSession,
    experiment_id: uuid.UUID,
    *,
    status: str,
    mlflow_experiment_id: str | None = None,
) -> None:
    values: dict = {"status": status}
    if mlflow_experiment_id is not None:
        values["mlflow_experiment_id"] = mlflow_experiment_id
    await db.execute(
        update(Experiment).where(Experiment.id == experiment_id).values(**values)
    )
    await db.flush()


async def delete_experiment(db: AsyncSession, experiment_id: uuid.UUID) -> None:
    """Delete an experiment and all its children. These tables carry no FK
    cascade (plain UUID columns), so children are removed explicitly: results
    → trials → questions → experiment."""
    trial_ids = (await db.execute(
        select(ExperimentTrial.id).where(ExperimentTrial.experiment_id == experiment_id)
    )).scalars().all()
    if trial_ids:
        await db.execute(
            delete(ExperimentTrialResult).where(ExperimentTrialResult.trial_id.in_(trial_ids))
        )
    await db.execute(
        delete(ExperimentTrial).where(ExperimentTrial.experiment_id == experiment_id)
    )
    await db.execute(
        delete(ExperimentQuestion).where(ExperimentQuestion.experiment_id == experiment_id)
    )
    await db.execute(delete(Experiment).where(Experiment.id == experiment_id))
    await db.flush()


async def set_champion(
    db: AsyncSession, experiment_id: uuid.UUID, trial_id: uuid.UUID,
) -> None:
    await db.execute(
        update(Experiment)
        .where(Experiment.id == experiment_id)
        .values(champion_trial_id=trial_id)
    )
    await db.flush()


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------

async def add_question(
    db: AsyncSession,
    *,
    experiment_id: uuid.UUID,
    question: str,
    reference_answer: str | None,
    ord: int,
) -> ExperimentQuestion:
    row = ExperimentQuestion(
        experiment_id=experiment_id,
        question=question,
        reference_answer=reference_answer,
        ord=ord,
    )
    db.add(row)
    await db.flush()
    return row


async def list_questions(
    db: AsyncSession, experiment_id: uuid.UUID,
) -> list[ExperimentQuestion]:
    return list((await db.execute(
        select(ExperimentQuestion)
        .where(ExperimentQuestion.experiment_id == experiment_id)
        .order_by(ExperimentQuestion.ord, ExperimentQuestion.created_at)
    )).scalars().all())


async def delete_question(
    db: AsyncSession, question_id: uuid.UUID,
) -> None:
    row = (await db.execute(
        select(ExperimentQuestion).where(ExperimentQuestion.id == question_id)
    )).scalar_one_or_none()
    if row is not None:
        await db.delete(row)
        await db.flush()


# ---------------------------------------------------------------------------
# Trials
# ---------------------------------------------------------------------------

async def create_trial(
    db: AsyncSession,
    *,
    experiment_id: uuid.UUID,
    name: str,
    workspace_config_snapshot: dict,
    is_baseline: bool = False,
    ingestion_overrides: dict | None = None,
) -> ExperimentTrial:
    row = ExperimentTrial(
        experiment_id=experiment_id,
        name=name,
        is_baseline=is_baseline,
        workspace_config_snapshot=workspace_config_snapshot,
        ingestion_overrides=ingestion_overrides,
        status="pending",
    )
    db.add(row)
    await db.flush()
    return row


async def get_trial(
    db: AsyncSession, trial_id: uuid.UUID,
) -> ExperimentTrial | None:
    return (await db.execute(
        select(ExperimentTrial).where(ExperimentTrial.id == trial_id)
    )).scalar_one_or_none()


async def list_trials(
    db: AsyncSession, experiment_id: uuid.UUID,
) -> list[ExperimentTrial]:
    return list((await db.execute(
        select(ExperimentTrial)
        .where(ExperimentTrial.experiment_id == experiment_id)
        .order_by(ExperimentTrial.is_baseline.desc(), ExperimentTrial.created_at)
    )).scalars().all())


async def delete_trial(db: AsyncSession, trial_id: uuid.UUID) -> None:
    row = (await db.execute(
        select(ExperimentTrial).where(ExperimentTrial.id == trial_id)
    )).scalar_one_or_none()
    if row is not None:
        await db.delete(row)
        await db.flush()


async def update_trial(
    db: AsyncSession,
    trial_id: uuid.UUID,
    *,
    name: str | None = None,
    workspace_config_snapshot: dict | None = None,
    ingestion_overrides: dict | None = None,
) -> ExperimentTrial | None:
    row = (await db.execute(
        select(ExperimentTrial).where(ExperimentTrial.id == trial_id)
    )).scalar_one_or_none()
    if row is None:
        return None
    if name is not None:
        row.name = name
    if workspace_config_snapshot is not None:
        row.workspace_config_snapshot = workspace_config_snapshot
    if ingestion_overrides is not None:
        row.ingestion_overrides = ingestion_overrides or None
    await db.flush()
    return row


async def update_trial_status(
    db: AsyncSession,
    trial_id: uuid.UUID,
    *,
    status: str,
    mlflow_run_id: str | None = None,
) -> None:
    values: dict = {"status": status}
    if mlflow_run_id is not None:
        values["mlflow_run_id"] = mlflow_run_id
    await db.execute(
        update(ExperimentTrial).where(ExperimentTrial.id == trial_id).values(**values)
    )
    await db.flush()


async def update_trial_metrics(
    db: AsyncSession,
    trial_id: uuid.UUID,
    *,
    avg_faithfulness: float | None,
    avg_relevance: float | None,
    avg_correctness: float | None,
    composite_score: float | None,
    avg_tokens_in: float | None,
    avg_tokens_out: float | None,
    avg_elapsed_ms: float | None,
    avg_tool_calls: float | None,
    avg_iterations: float | None = None,
    efficiency_score: float | None = None,
    avg_tool_selection: float | None = None,
    avg_tool_arguments: float | None = None,
    avg_tool_efficiency: float | None = None,
    trajectory_score: float | None = None,
) -> None:
    await db.execute(
        update(ExperimentTrial)
        .where(ExperimentTrial.id == trial_id)
        .values(
            avg_faithfulness=avg_faithfulness,
            avg_relevance=avg_relevance,
            avg_correctness=avg_correctness,
            composite_score=composite_score,
            avg_tokens_in=avg_tokens_in,
            avg_tokens_out=avg_tokens_out,
            avg_elapsed_ms=avg_elapsed_ms,
            avg_tool_calls=avg_tool_calls,
            avg_iterations=avg_iterations,
            efficiency_score=efficiency_score,
            avg_tool_selection=avg_tool_selection,
            avg_tool_arguments=avg_tool_arguments,
            avg_tool_efficiency=avg_tool_efficiency,
            trajectory_score=trajectory_score,
        )
    )
    await db.flush()


# ---------------------------------------------------------------------------
# Trial results
# ---------------------------------------------------------------------------

async def create_trial_result(
    db: AsyncSession,
    *,
    trial_id: uuid.UUID,
    question_id: uuid.UUID,
    answer: str,
    enhanced_query: str | None,
    faithfulness: float | None,
    relevance: float | None,
    correctness: float | None,
    judge_rationale: str | None,
    judge_raw: dict | None,
    tokens_in: int,
    tokens_out: int,
    elapsed_ms: int | None,
    tool_calls: list | None,
    iterations: int = 0,
    retrieval_hits: int,
    thread_stats_id: uuid.UUID | None,
    mlflow_run_id: str | None,
    error: str | None,
    tool_selection: float | None = None,
    tool_arguments: float | None = None,
    tool_efficiency: float | None = None,
    trajectory_rationale: str | None = None,
) -> ExperimentTrialResult:
    row = ExperimentTrialResult(
        trial_id=trial_id,
        question_id=question_id,
        answer=answer,
        enhanced_query=enhanced_query,
        faithfulness=faithfulness,
        relevance=relevance,
        correctness=correctness,
        judge_rationale=judge_rationale,
        judge_raw=judge_raw,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        elapsed_ms=elapsed_ms,
        tool_calls=tool_calls,
        iterations=iterations,
        retrieval_hits=retrieval_hits,
        thread_stats_id=thread_stats_id,
        mlflow_run_id=mlflow_run_id,
        error=error,
        tool_selection=tool_selection,
        tool_arguments=tool_arguments,
        tool_efficiency=tool_efficiency,
        trajectory_rationale=trajectory_rationale,
    )
    db.add(row)
    await db.flush()
    return row


async def list_results_for_trial(
    db: AsyncSession, trial_id: uuid.UUID,
) -> list[ExperimentTrialResult]:
    return list((await db.execute(
        select(ExperimentTrialResult)
        .where(ExperimentTrialResult.trial_id == trial_id)
        .order_by(ExperimentTrialResult.created_at)
    )).scalars().all())
