"""Experiment orchestrator.

Runs every trial of an experiment against its eval-question set with the
trial's candidate workspace config injected as an ephemeral override (the live
workspace config is never touched). Each (trial, question) produces an answer
via ``run_agent``, which is then scored by the LLM judge. Results are persisted
per question, aggregated to trial-level means, and logged to a per-experiment
MLflow experiment.

Phase 1: workspace-config variants only. Ingestion-config variants (re-ingest
into scratch collections) are a Phase 2 extension; the data model already
carries ``ingestion_overrides`` / ``scratch_collections``.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from ..agent import experiment_overrides
from ..agent.classifier import classify_query
from ..agent.runner import run_agent
from ..agent.system_prompt import assemble_workspace_system_prompt
from ..agent.thread_store import EXPERIMENT_THREAD_STORE
from ..agent.workflow import run_workflow
from ..orm.models.experiment import ExperimentThread, ExperimentThreadMessage
from ..core.config import get_settings
from ..core.database import AsyncSessionLocal
from ..core.logger import get_logger
from ..orm.models.experiment import Experiment, ExperimentQuestion, ExperimentTrial
from ..orm.repository import database as repo
from ..orm.repository import experiments as exp_repo
from . import judge as judge_mod
from . import mlflow_log

logger = get_logger("EXPERIMENTS/ORCHESTRATOR")


async def run_experiment(experiment_id: uuid.UUID, current_user: dict[str, Any]) -> None:
    """Top-level entry, run as a background task. Owns its own DB sessions so
    it is independent of any request lifecycle. Never raises to the caller —
    failures are recorded on the experiment row."""
    try:
        async with AsyncSessionLocal() as db:
            experiment = await exp_repo.get_experiment(db, experiment_id)
            if experiment is None:
                logger.log(f"run_experiment: {experiment_id} not found", level="error")
                return
            questions = await exp_repo.list_questions(db, experiment_id)
            trials = await exp_repo.list_trials(db, experiment_id)
            workspace = await repo.get_workspace_by_id(db, experiment.workspace_id)
            if workspace is None:
                await exp_repo.update_experiment_status(db, experiment_id, status="failed")
                await db.commit()
                return

            mlflow_experiment_id = mlflow_log.ensure_experiment(experiment_id)
            await exp_repo.update_experiment_status(
                db, experiment_id, status="running",
                mlflow_experiment_id=mlflow_experiment_id,
            )
            await db.commit()

        # Trials run sequentially (shared embedding/LLM providers + future
        # re-ingestion). Question fan-out within a trial is bounded below.
        for trial in trials:
            await _run_trial(
                experiment_id=experiment_id,
                workspace_id=experiment.workspace_id,
                judge_provider_id=experiment.judge_provider_id,
                mlflow_experiment_id=mlflow_experiment_id,
                trial_id=trial.id,
                trial_name=trial.name,
                is_baseline=trial.is_baseline,
                questions=[(q.id, q.question, q.reference_answer) for q in questions],
                current_user=current_user,
            )

        async with AsyncSessionLocal() as db:
            await exp_repo.update_experiment_status(db, experiment_id, status="completed")
            await db.commit()
        logger.log(f"experiment {experiment_id} completed ({len(trials)} trials)")
    except Exception as exc:  # noqa: BLE001
        logger.log(f"experiment {experiment_id} failed: {exc!r}", level="error")
        try:
            async with AsyncSessionLocal() as db:
                await exp_repo.update_experiment_status(db, experiment_id, status="failed")
                await db.commit()
        except Exception:  # noqa: BLE001
            pass


async def _run_trial(
    *,
    experiment_id: uuid.UUID,
    workspace_id: uuid.UUID,
    judge_provider_id: uuid.UUID | None,
    mlflow_experiment_id: str | None,
    trial_id: uuid.UUID,
    trial_name: str,
    is_baseline: bool,
    questions: list[tuple[uuid.UUID, str, str | None]],
    current_user: dict[str, Any],
) -> None:
    async with AsyncSessionLocal() as db:
        trial = await exp_repo.get_trial(db, trial_id)
        if trial is None:
            return
        snapshot = dict(trial.workspace_config_snapshot or {})
        ingestion_overrides = dict(trial.ingestion_overrides or {})
        await exp_repo.update_trial_status(db, trial_id, status="running")
        await db.commit()

    # Force MLflow tracing on for the trial regardless of the live toggle, so
    # each turn is traced; experiment-level rollup is logged separately below.
    override_cfg = {**snapshot, "mlflow": {**(snapshot.get("mlflow") or {}), "enabled": True}}

    # Ingestion variant (#2): if the trial overrides ingestion config, re-ingest
    # a bounded fixed doc subset into a scratch collection per data source, then
    # point retrieval at it via the experiment-overrides block. Scratch
    # collections are torn down in the finally below.
    scratch_collections: dict[str, str] = {}
    if ingestion_overrides:
        scratch_collections = await _prepare_ingestion_variants(
            trial_id=trial_id,
            ingestion_overrides=ingestion_overrides,
        )
        if scratch_collections:
            ov = dict(override_cfg.get(experiment_overrides.OVERRIDE_KEY) or {})
            ov["rag_collection_by_ds"] = scratch_collections
            override_cfg[experiment_overrides.OVERRIDE_KEY] = ov
            async with AsyncSessionLocal() as db:
                await exp_repo.update_trial_status(db, trial_id, status="running")
                # Record scratch collections for cleanup/observability.
                trial_row = await exp_repo.get_trial(db, trial_id)
                if trial_row is not None:
                    trial_row.scratch_collections = scratch_collections
                    await db.commit()

    settings = get_settings()
    sem = asyncio.Semaphore(max(1, int(settings.mlflow_autopilot_max_concurrency)))

    async def _one(qid: uuid.UUID, question: str, reference: str | None) -> dict[str, Any]:
        async with sem:
            return await _run_question(
                experiment_id=experiment_id,
                workspace_id=workspace_id,
                judge_provider_id=judge_provider_id,
                trial_id=trial_id,
                question_id=qid,
                question=question,
                reference_answer=reference,
                override_cfg=override_cfg,
                current_user=current_user,
            )

    try:
        results = await asyncio.gather(
            *[_one(qid, q, ref) for qid, q, ref in questions],
            return_exceptions=True,
        )
    finally:
        # Tear down scratch collections no matter what — re-embedded docs are
        # expensive to leave lying around and must never pollute the live index.
        if scratch_collections:
            await _purge_scratch_collections(scratch_collections)

    # Aggregate trial-level means over successful results.
    agg = _aggregate(results)
    async with AsyncSessionLocal() as db:
        await exp_repo.update_trial_metrics(db, trial_id, **agg["metrics"])
        run_id = mlflow_log.log_trial_run(
            mlflow_experiment_id=mlflow_experiment_id,
            experiment_id=experiment_id,
            trial_id=trial_id,
            trial_name=trial_name,
            is_baseline=is_baseline,
            swept_params=_swept_params(override_cfg),
            metrics={
                "judge.faithfulness": agg["metrics"]["avg_faithfulness"],
                "judge.relevance": agg["metrics"]["avg_relevance"],
                "judge.correctness": agg["metrics"]["avg_correctness"],
                "judge.composite": agg["metrics"]["composite_score"],
                "op.avg_tokens_in": agg["metrics"]["avg_tokens_in"],
                "op.avg_tokens_out": agg["metrics"]["avg_tokens_out"],
                "op.avg_elapsed_ms": agg["metrics"]["avg_elapsed_ms"],
                "op.avg_tool_calls": agg["metrics"]["avg_tool_calls"],
                "op.avg_iterations": agg["metrics"]["avg_iterations"],
                "agent.efficiency": agg["metrics"]["efficiency_score"],
                "tool.selection": agg["metrics"]["avg_tool_selection"],
                "tool.arguments": agg["metrics"]["avg_tool_arguments"],
                "tool.efficiency": agg["metrics"]["avg_tool_efficiency"],
                "tool.trajectory": agg["metrics"]["trajectory_score"],
            },
        )
        await exp_repo.update_trial_status(db, trial_id, status="scored", mlflow_run_id=run_id)
        await db.commit()


async def _run_question(
    *,
    experiment_id: uuid.UUID,
    workspace_id: uuid.UUID,
    judge_provider_id: uuid.UUID | None,
    trial_id: uuid.UUID,
    question_id: uuid.UUID,
    question: str,
    reference_answer: str | None,
    override_cfg: dict[str, Any],
    current_user: dict[str, Any],
) -> dict[str, Any]:
    """Run one question through the agent with the trial config, judge the
    answer, and persist an ExperimentTrialResult. Each question owns its own
    session (concurrent fan-out). Never raises — errors are recorded."""
    async with AsyncSessionLocal() as db:
        composite: float | None = None
        try:
            workspace = await repo.get_workspace_by_id(db, workspace_id)
            thread = await _create_experiment_thread(
                db,
                experiment_id=experiment_id,
                trial_id=trial_id,
                workspace_id=workspace_id,
                user_id=_user_id(current_user),
                override_cfg=override_cfg,
            )
            # Honor the workspace's routing exactly as the live chat path does
            # (chat/service.run_thread_chat): when the query router is on,
            # classify and dispatch to workflow vs agent. Otherwise the
            # baseline wouldn't reproduce the playground for router-enabled
            # workspaces — it would force every query down the agent path.
            path = "agent"
            if bool(override_cfg.get("query_router_enabled", False)):
                http_timeout = float(override_cfg.get("agent_http_timeout", get_settings().agent_http_timeout))
                path = await classify_query(
                    db, workspace=workspace, user_query=question, http_timeout=http_timeout,
                    workspace_config_override=override_cfg,
                )
            runner_fn = run_workflow if path == "workflow" else run_agent
            # LLM-provider variant: when the trial sweeps the completion
            # provider, force it here so this trial answers with that provider
            # instead of the workspace default. None → workspace default.
            override_provider_id = experiment_overrides.llm_provider_id(override_cfg)
            result = await runner_fn(
                db,
                thread_id=thread.id,
                user_query=question,
                current_user=current_user,
                retrieval_path=path if bool(override_cfg.get("query_router_enabled", False)) else None,
                workspace_config_override=override_cfg,
                thread_store=EXPERIMENT_THREAD_STORE,
                override_llm_provider_id=override_provider_id,
            )
            answer = result.response or ""

            stats = await repo.get_thread_stats_by_assistant_message_id(
                db, result.final_message_id,
            )
            context, hit_count = await _retrieved_context(db, stats)

            scores = await judge_mod.judge_answer(
                db,
                workspace=workspace,
                question=question,
                reference_answer=reference_answer,
                answer=answer,
                retrieved_context=context,
                judge_provider_id=judge_provider_id,
            )
            composite = judge_mod.composite_score(scores)

            # Tool-trajectory judging (#3b): score HOW tools were used. Only
            # runs when the turn actually called tools (workflow path is
            # tool-free → trace empty → null scores, not persisted as zeros).
            trace_dicts = [
                {"name": t.name, "arguments": t.arguments, "result": t.result, "error": t.error}
                for t in result.tool_trace
            ]
            traj = await judge_mod.judge_tool_trajectory(
                db,
                workspace=workspace,
                question=question,
                tool_trace=trace_dicts,
                judge_provider_id=judge_provider_id,
            )

            await exp_repo.create_trial_result(
                db,
                trial_id=trial_id,
                question_id=question_id,
                answer=answer,
                enhanced_query=(stats.user_query_enhanced if stats else None),
                faithfulness=scores.faithfulness,
                relevance=scores.relevance,
                correctness=scores.correctness,
                judge_rationale=scores.rationale,
                judge_raw=scores.raw or None,
                tokens_in=(stats.tokens_in if stats else 0),
                tokens_out=(stats.tokens_out if stats else 0),
                elapsed_ms=(stats.elapsed_ms if stats else None),
                tool_calls=(stats.tool_calls if stats else None),
                iterations=result.iterations,
                retrieval_hits=hit_count,
                thread_stats_id=(stats.id if stats else None),
                mlflow_run_id=(stats.mlflow_run_id if stats else None),
                error=None,
                tool_selection=traj.tool_selection,
                tool_arguments=traj.tool_arguments,
                tool_efficiency=traj.tool_efficiency,
                trajectory_rationale=traj.rationale,
            )
            await db.commit()
            return {
                "ok": True,
                "faithfulness": scores.faithfulness,
                "relevance": scores.relevance,
                "correctness": scores.correctness,
                "composite": composite,
                "tokens_in": (stats.tokens_in if stats else 0),
                "tokens_out": (stats.tokens_out if stats else 0),
                "elapsed_ms": (stats.elapsed_ms if stats else None),
                # tool_calls = invocations this turn; iterations = agent-loop turns.
                "tool_calls": len(result.tool_trace),
                "iterations": result.iterations,
                "tool_selection": traj.tool_selection,
                "tool_arguments": traj.tool_arguments,
                "tool_efficiency": traj.tool_efficiency,
                "trajectory": judge_mod.trajectory_composite(traj),
            }
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"trial {trial_id} question {question_id} failed: {exc!r}", level="error",
            )
            await db.rollback()
            try:
                await exp_repo.create_trial_result(
                    db,
                    trial_id=trial_id,
                    question_id=question_id,
                    answer="",
                    enhanced_query=None,
                    faithfulness=None,
                    relevance=None,
                    correctness=None,
                    judge_rationale=None,
                    judge_raw=None,
                    tokens_in=0,
                    tokens_out=0,
                    elapsed_ms=None,
                    tool_calls=None,
                    retrieval_hits=0,
                    thread_stats_id=None,
                    mlflow_run_id=None,
                    error=str(exc),
                )
                await db.commit()
            except Exception:  # noqa: BLE001
                await db.rollback()
            return {"ok": False}


async def _retrieved_context(db, stats) -> tuple[str, int]:
    """Re-fetch the text of the chunks that retrieval surfaced for this turn,
    so the judge can score faithfulness. The ThreadStats trace stores chunk
    ids only. Returns (context_text, hit_count)."""
    if stats is None:
        return "", 0
    hits: list[dict] = []
    for stream in (stats.chunks_retrieved_vector, stats.chunks_retrieved_bm25):
        if isinstance(stream, list):
            hits.extend(stream)
    chunk_ids: list[uuid.UUID] = []
    seen: set[str] = set()
    for h in hits:
        cid = h.get("chunk_id") if isinstance(h, dict) else None
        if not cid or cid in seen:
            continue
        seen.add(cid)
        try:
            chunk_ids.append(uuid.UUID(str(cid)))
        except (TypeError, ValueError):
            continue
    if not chunk_ids:
        return "", 0
    by_id = await exp_repo.get_chunks_content_by_ids(db, chunk_ids)
    blocks = [text for text in by_id.values() if text]
    return "\n\n---\n\n".join(blocks), len(chunk_ids)


def _aggregate(results: list[Any]) -> dict[str, Any]:
    ok = [r for r in results if isinstance(r, dict) and r.get("ok")]

    def mean(key: str) -> float | None:
        vals = [r[key] for r in ok if r.get(key) is not None]
        return sum(vals) / len(vals) if vals else None

    composite = mean("composite")
    avg_iters = mean("iterations")
    return {
        "metrics": {
            "avg_faithfulness": mean("faithfulness"),
            "avg_relevance": mean("relevance"),
            "avg_correctness": mean("correctness"),
            "composite_score": composite,
            "avg_tokens_in": mean("tokens_in"),
            "avg_tokens_out": mean("tokens_out"),
            "avg_elapsed_ms": mean("elapsed_ms"),
            "avg_tool_calls": mean("tool_calls"),
            "avg_iterations": avg_iters,
            # Efficiency = answer quality per agent-loop turn. Rewards configs
            # that reach the same quality in fewer turns. None when either
            # input is missing. (One turn is the floor, so divide by max(1, …).)
            "efficiency_score": (
                composite / max(1.0, avg_iters)
                if composite is not None and avg_iters is not None
                else None
            ),
            # Tool-trajectory means (#3b) over questions that called tools.
            "avg_tool_selection": mean("tool_selection"),
            "avg_tool_arguments": mean("tool_arguments"),
            "avg_tool_efficiency": mean("tool_efficiency"),
            "trajectory_score": mean("trajectory"),
        }
    }


def _swept_params(cfg: dict[str, Any]) -> dict[str, Any]:
    """Flatten the config keys most worth comparing in MLflow's params view."""
    out: dict[str, Any] = {}
    rag = ((cfg.get("retrieval") or {}).get("rag") or {})
    for key in (
        "top_k", "method", "rerank_top_n", "rerank_kind",
        "query_rewrite_enabled", "query_expansion_count", "hyde_enabled", "rrf_k",
        "min_similarity",
    ):
        if key in rag:
            out[f"rag.{key}"] = rag[key]
    generation = cfg.get("generation") or {}
    for key in ("temperature", "top_p", "random_seed"):
        if key in generation:
            out[f"gen.{key}"] = generation[key]
    for key in ("agent_max_iters", "query_router_enabled"):
        if key in cfg:
            out[key] = cfg[key]
    ov = cfg.get(experiment_overrides.OVERRIDE_KEY) or {}
    if isinstance(ov, dict) and ov.get("llm_provider_id"):
        out["llm.provider_id"] = str(ov["llm_provider_id"])
    return out


async def _create_experiment_thread(
    db,
    *,
    experiment_id: uuid.UUID,
    trial_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    override_cfg: dict[str, Any] | None = None,
) -> ExperimentThread:
    """Create a scratch thread in the EXPERIMENT tables (not runtime.thread),
    so experiment conversations never appear in the playground's thread list.
    Seeds the system prompt at turn_ord=0 — using the trial's system_prompt
    override when set, else the assembled workspace system prompt."""
    thread = ExperimentThread(
        label=f"exp-{experiment_id}-trial-{trial_id}",
        workspace_id=workspace_id,
        user_id=user_id,
        last_used_llm_provider_id=None,
    )
    db.add(thread)
    await db.flush()

    if experiment_overrides.has_override(override_cfg, "system_prompt"):
        system_text = experiment_overrides.override_text(override_cfg, "system_prompt")
    else:
        system_text = await assemble_workspace_system_prompt(db, workspace_id)
    if system_text:
        db.add(ExperimentThreadMessage(
            thread_id=thread.id,
            role="system",
            content=system_text,
            turn_ord=0,
        ))
        await db.flush()
    return thread


# Bounded fixed doc subset for ingestion variants — every trial re-chunks the
# SAME deterministic slice (see prepare_data_source max_items), so re-embedding
# stays cheap and comparisons are fair.
INGEST_VARIANT_MAX_DOCS = 25


async def _prepare_ingestion_variants(
    *,
    trial_id: uuid.UUID,
    ingestion_overrides: dict[str, Any],
) -> dict[str, str]:
    """For each data source referenced by the trial's ingestion overrides,
    create a scratch collection and re-ingest a bounded doc subset with the
    overridden chunker config. Returns {data_source_id: scratch_collection_id}.

    ``ingestion_overrides`` is keyed by data_source_id (string) → config patch
    (e.g. {"chunker": {"strategy": "token", "size": 400}}). Failures on one
    data source are logged and skipped — the trial still runs on the others.
    """
    from ..ingestion.orchestrator import run_rag_ingestion_variant

    result: dict[str, str] = {}
    for ds_id_str, patch in ingestion_overrides.items():
        try:
            ds_id = uuid.UUID(str(ds_id_str))
        except (TypeError, ValueError):
            logger.log(f"ingestion variant: bad data_source_id {ds_id_str!r}", level="error")
            continue
        try:
            async with AsyncSessionLocal() as db:
                coll = await repo.create_document_collection(
                    db, name=f"exp-trial-{trial_id}-{ds_id}",
                )
                coll_id = coll.id
                await db.commit()
            stats = await run_rag_ingestion_variant(
                ds_id,
                config_override=(patch if isinstance(patch, dict) else {}),
                scratch_collection_id=coll_id,
                max_items=INGEST_VARIANT_MAX_DOCS,
            )
            logger.log(
                f"ingestion variant: ds={ds_id} scratch={coll_id} stats={stats}"
            )
            result[str(ds_id)] = str(coll_id)
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"ingestion variant failed ds={ds_id} trial={trial_id}: {exc!r}",
                level="error",
            )
    return result


async def _purge_scratch_collections(scratch: dict[str, str]) -> None:
    for coll_id_str in scratch.values():
        try:
            cid = uuid.UUID(str(coll_id_str))
        except (TypeError, ValueError):
            continue
        try:
            async with AsyncSessionLocal() as db:
                removed = await repo.purge_collection(db, cid)
                await db.commit()
            logger.log(f"ingestion variant cleanup: purged collection {cid} ({removed} docs)")
        except Exception as exc:  # noqa: BLE001
            logger.log(f"ingestion variant cleanup failed for {coll_id_str}: {exc!r}", level="error")


def _user_id(current_user: dict[str, Any]) -> uuid.UUID | None:
    sub = current_user.get("sub")
    if not sub:
        return None
    try:
        return uuid.UUID(str(sub))
    except (TypeError, ValueError):
        return None
