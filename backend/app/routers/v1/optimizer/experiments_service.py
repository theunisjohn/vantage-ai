"""Service layer for the optimizer experiments surface (Phase 2 of the
optimizer plan). CRUD for experiments/questions/trials, run dispatch, status
polling, results comparison, and champion actualize.
"""

from __future__ import annotations

import asyncio
import io
import math
import re
import uuid
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ....agent import experiment_overrides
from ....core.config import get_settings
from ....orm.models.workspace import Workspace, WorkspaceLlmProvider, WorkspacePromptStore
from ....agent.system_prompt import assemble_workspace_system_prompt
from ....orm.models.llm import PromptStore
from ....experiments.orchestrator import run_experiment
from ....orm.repository import database as repo
from ....orm.repository import experiments as exp_repo

# Cap on the number of config variants (non-baseline trials) an experiment may
# hold. The auto-created baseline trial does not count against this.
MAX_VARIANTS_PER_EXPERIMENT = 10


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def _experiment_response(exp: Any) -> dict[str, Any]:
    return {
        "id": str(exp.id),
        "workspace_id": str(exp.workspace_id),
        "name": exp.name,
        "description": exp.description,
        "status": exp.status,
        "judge_provider_id": str(exp.judge_provider_id) if exp.judge_provider_id else None,
        "mlflow_experiment_id": exp.mlflow_experiment_id,
        "champion_trial_id": str(exp.champion_trial_id) if exp.champion_trial_id else None,
        "created_at": exp.created_at.isoformat() if exp.created_at else None,
    }


def _question_response(q: Any) -> dict[str, Any]:
    return {
        "id": str(q.id),
        "question": q.question,
        "reference_answer": q.reference_answer,
        "ord": q.ord,
    }


def _trial_response(t: Any) -> dict[str, Any]:
    return {
        "id": str(t.id),
        "name": t.name,
        "is_baseline": t.is_baseline,
        "status": t.status,
        "workspace_config_snapshot": t.workspace_config_snapshot,
        "ingestion_overrides": t.ingestion_overrides,
        "mlflow_run_id": t.mlflow_run_id,
        "metrics": {
            "avg_faithfulness": t.avg_faithfulness,
            "avg_relevance": t.avg_relevance,
            "avg_correctness": t.avg_correctness,
            "composite_score": t.composite_score,
            "avg_tokens_in": t.avg_tokens_in,
            "avg_tokens_out": t.avg_tokens_out,
            "avg_elapsed_ms": t.avg_elapsed_ms,
            "avg_tool_calls": t.avg_tool_calls,
            "avg_iterations": t.avg_iterations,
            "efficiency_score": t.efficiency_score,
            "avg_tool_selection": t.avg_tool_selection,
            "avg_tool_arguments": t.avg_tool_arguments,
            "avg_tool_efficiency": t.avg_tool_efficiency,
            "trajectory_score": t.trajectory_score,
        },
    }


def _result_response(r: Any) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "question_id": str(r.question_id),
        "answer": r.answer,
        "enhanced_query": r.enhanced_query,
        "faithfulness": r.faithfulness,
        "relevance": r.relevance,
        "correctness": r.correctness,
        "judge_rationale": r.judge_rationale,
        "tokens_in": r.tokens_in,
        "tokens_out": r.tokens_out,
        "elapsed_ms": r.elapsed_ms,
        "iterations": r.iterations,
        "retrieval_hits": r.retrieval_hits,
        "tool_selection": r.tool_selection,
        "tool_arguments": r.tool_arguments,
        "tool_efficiency": r.tool_efficiency,
        "trajectory_rationale": r.trajectory_rationale,
        "mlflow_run_id": r.mlflow_run_id,
        "error": r.error,
    }


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

async def create_experiment(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    name: str,
    description: str | None,
    judge_provider_id: uuid.UUID | None,
    current_user: dict[str, Any],
) -> dict[str, Any]:
    workspace = await repo.get_workspace_by_id(db, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    baseline = await repo.get_latest_workspace_config_dict(db, workspace_id)
    created_by = _user_id(current_user)
    exp = await exp_repo.create_experiment(
        db,
        workspace_id=workspace_id,
        name=name,
        description=description,
        baseline_config=baseline,
        judge_provider_id=judge_provider_id,
        created_by=created_by,
    )
    # Convenience: seed a baseline trial from the live config so the admin
    # always has a control to compare variants against.
    await exp_repo.create_trial(
        db,
        experiment_id=exp.id,
        name="Baseline (live config)",
        workspace_config_snapshot=baseline,
        is_baseline=True,
    )
    await db.commit()
    return _experiment_response(exp)


async def list_experiments(
    db: AsyncSession, *, workspace_id: uuid.UUID | None,
) -> list[dict[str, Any]]:
    rows = (
        await exp_repo.list_experiments_for_workspace(db, workspace_id)
        if workspace_id is not None
        else await exp_repo.list_all_experiments(db)
    )
    return [_experiment_response(r) for r in rows]


async def delete_experiment(db: AsyncSession, experiment_id: uuid.UUID) -> None:
    exp = await _require_experiment(db, experiment_id)
    if exp.status == "running":
        raise HTTPException(status_code=409, detail="Stop the run before deleting")
    await exp_repo.delete_experiment(db, experiment_id)
    await db.commit()


async def get_experiment_detail(
    db: AsyncSession, experiment_id: uuid.UUID,
) -> dict[str, Any]:
    exp = await _require_experiment(db, experiment_id)
    questions = await exp_repo.list_questions(db, experiment_id)
    trials = await exp_repo.list_trials(db, experiment_id)
    payload = _experiment_response(exp)
    payload["questions"] = [_question_response(q) for q in questions]
    payload["trials"] = [_trial_response(t) for t in trials]
    payload["workspace_context"] = await _workspace_context(db, exp.workspace_id)
    return payload


async def _workspace_context(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> dict[str, Any]:
    """Current prompts, available skills, and active retriever blocks for a
    workspace — used by the variant editor to pre-fill defaults so a new
    variant starts from the live configuration."""
    layout_prompts = await _prompt_texts_from_builder_layout(db, workspace_id)

    if layout_prompts.get("system"):
        system_prompt = "\n\n".join(layout_prompts["system"])
    else:
        system_prompt = await assemble_workspace_system_prompt(db, workspace_id)

    if layout_prompts.get("preamble"):
        preamble = "\n\n".join(layout_prompts["preamble"])
    else:
        preamble_rows = await repo.list_preamble_prompts_for_workspace(db, workspace_id)
        preamble = "\n\n".join(p.prompt_text for p in preamble_rows) if preamble_rows else ""

    if layout_prompts.get("classifier"):
        classifier_prompt = layout_prompts["classifier"][0]
    else:
        classifier_rows = await repo.list_classifier_prompts_for_workspace(db, workspace_id)
        classifier_prompt = classifier_rows[0].prompt_text if classifier_rows else ""

    skills = await repo.list_workspace_skills(db, workspace_id)

    # LLM providers linked to the workspace — the choices for the provider
    # variant dimension. The default is flagged so the editor can label it.
    llm_providers: list[dict[str, Any]] = []
    for link in await repo.list_workspace_llm_provider_links(db, workspace_id):
        prov = await repo.get_llm_provider_by_id(db, link.llm_provider_id)
        if prov is None:
            continue
        llm_providers.append({
            "id": str(prov.id),
            "name": prov.name,
            "provider": prov.provider,
            "is_default": bool(link.is_default),
        })

    cfg = await repo.get_latest_workspace_config_dict(db, workspace_id)
    retrieval = cfg.get("retrieval") if isinstance(cfg.get("retrieval"), dict) else {}

    # Data sources with a RAG ingestion — eligible for ingestion variants (#2).
    # Surface each one's current chunker config so the editor can pre-fill.
    rag_data_sources: list[dict[str, Any]] = []
    for link in await repo.list_workspace_data_source_links(db, workspace_id):
        ds = await repo.get_data_source_by_id(db, link.data_source_id)
        if ds is None:
            continue
        ings = await repo.list_ingestions_by_data_source_id(db, ds.id)
        rag_ing = next((i for i in ings if i.kind == "rag"), None)
        if rag_ing is None:
            continue
        ing_cfg = await repo.get_latest_ingestion_config_dict(db, rag_ing.id)
        rag_data_sources.append({
            "data_source_id": str(ds.id),
            "name": ds.name,
            "chunker": ing_cfg.get("chunker") or {"strategy": "character", "size": 1000, "overlap": 150},
        })

    return {
        "system_prompt": system_prompt or "",
        "preamble": preamble,
        "classifier_prompt": classifier_prompt,
        "skills": [
            {"id": str(s.id), "name": s.name, "identifier": s.identifier}
            for s in skills
        ],
        "llm_providers": llm_providers,
        # Active retriever kinds + their current params, so the editor only
        # shows graph/tabular fields when those retrievers are wired.
        "retrieval": retrieval,
        # Per-agent sampling overrides (canvas AI-provider node) so the
        # variant editor can seed generation sweeps from the live values.
        "generation": cfg.get("generation") if isinstance(cfg.get("generation"), dict) else {},
        "agent_max_iters": cfg.get("agent_max_iters", get_settings().agent_max_iters),
        "query_router_enabled": bool(cfg.get("query_router_enabled", False)),
        "rag_data_sources": rag_data_sources,
    }


async def _prompt_texts_from_builder_layout(
    db: AsyncSession,
    workspace_id: uuid.UUID,
) -> dict[str, list[str]]:
    """Resolve prompt roles from the saved builder canvas when available.

    Prompt roles live on the prompt node in ``workspace.config_layout``. The
    link table is still synced on save, but the layout is the closest source to
    what the admin actually configured in the builder, and it survives cases
    where the unified prompt-library/store link was created before a role was
    assigned.
    """
    workspace = await repo.get_workspace_by_id(db, workspace_id)
    layout = workspace.config_layout if workspace is not None else None
    if not isinstance(layout, dict):
        return {}

    nodes_raw = layout.get("nodes")
    edges_raw = layout.get("edges")
    if not isinstance(nodes_raw, list) or not isinstance(edges_raw, list):
        return {}

    wired_prompt_node_ids = {
        str(edge.get("source"))
        for edge in edges_raw
        if isinstance(edge, dict)
        and edge.get("target") == "agent"
        and edge.get("target_slot") == "prompt"
        and edge.get("source")
    }
    if not wired_prompt_node_ids:
        return {}

    prompt_refs: list[tuple[str, uuid.UUID]] = []
    for node in nodes_raw:
        if not isinstance(node, dict):
            continue
        if str(node.get("id")) not in wired_prompt_node_ids:
            continue
        if node.get("type") != "prompt" or not node.get("ref_id"):
            continue
        try:
            prompt_id = uuid.UUID(str(node["ref_id"]))
        except ValueError:
            continue
        prompt_type = str(node.get("prompt_type") or "system").strip().lower()
        if prompt_type not in {"system", "preamble", "classifier"}:
            prompt_type = "system"
        prompt_refs.append((prompt_type, prompt_id))

    if not prompt_refs:
        return {}

    prompt_ids = list(dict.fromkeys(prompt_id for _, prompt_id in prompt_refs))
    rows = (
        await db.execute(select(PromptStore).where(PromptStore.id.in_(prompt_ids)))
    ).scalars().all()
    by_id = {row.id: row for row in rows}

    out: dict[str, list[str]] = {"system": [], "preamble": [], "classifier": []}
    for prompt_type, prompt_id in prompt_refs:
        row = by_id.get(prompt_id)
        if row is None:
            continue
        text = (row.prompt_text or "").strip()
        if text:
            out[prompt_type].append(text)
    return {key: texts for key, texts in out.items() if texts}


async def add_question(
    db: AsyncSession,
    *,
    experiment_id: uuid.UUID,
    question: str,
    reference_answer: str | None,
) -> dict[str, Any]:
    await _require_experiment(db, experiment_id)
    existing = await exp_repo.list_questions(db, experiment_id)
    q = await exp_repo.add_question(
        db,
        experiment_id=experiment_id,
        question=question,
        reference_answer=reference_answer,
        ord=len(existing),
    )
    await db.commit()
    return _question_response(q)


def _parse_ground_truth_sheet(
    file_bytes: bytes, *, skip_first_row: bool,
) -> list[tuple[str, str | None]]:
    """Read column A (question) and column B (answer) from the first sheet of
    an .xlsx workbook. Rows whose question cell is empty are skipped. Returns
    a list of (question, reference_answer) pairs. Raises ValueError on an
    unreadable/empty workbook so the caller can surface a 400."""
    try:
        wb = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(
            "Could not read the file as an .xlsx workbook. Export the sheet as "
            "Excel (.xlsx) and try again."
        ) from exc
    try:
        ws = wb.active
        if ws is None:
            raise ValueError("The workbook has no readable sheet.")
        out: list[tuple[str, str | None]] = []
        for idx, row in enumerate(
            ws.iter_rows(min_col=1, max_col=2, values_only=True)
        ):
            if skip_first_row and idx == 0:
                continue
            a = row[0] if len(row) > 0 else None
            b = row[1] if len(row) > 1 else None
            question = str(a).strip() if a is not None else ""
            if not question:
                continue
            reference = str(b).strip() if b is not None else ""
            out.append((question, reference or None))
        return out
    finally:
        wb.close()


async def import_questions(
    db: AsyncSession,
    *,
    experiment_id: uuid.UUID,
    file_bytes: bytes,
    skip_first_row: bool,
) -> dict[str, Any]:
    """Bulk-add eval questions from an uploaded ground-truth sheet (column A =
    question, column B = expected answer). Appended after any existing
    questions, preserving order."""
    await _require_experiment(db, experiment_id)
    try:
        parsed = _parse_ground_truth_sheet(file_bytes, skip_first_row=skip_first_row)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not parsed:
        raise HTTPException(
            status_code=400,
            detail="No questions found in column A of the uploaded sheet.",
        )
    existing = await exp_repo.list_questions(db, experiment_id)
    base_ord = len(existing)
    for offset, (question, reference) in enumerate(parsed):
        await exp_repo.add_question(
            db,
            experiment_id=experiment_id,
            question=question,
            reference_answer=reference,
            ord=base_ord + offset,
        )
    await db.commit()
    return {"imported": len(parsed)}


async def delete_question(
    db: AsyncSession, *, experiment_id: uuid.UUID, question_id: uuid.UUID,
) -> None:
    await _require_experiment(db, experiment_id)
    await exp_repo.delete_question(db, question_id)
    await db.commit()


async def add_trial(
    db: AsyncSession,
    *,
    experiment_id: uuid.UUID,
    name: str,
    workspace_config_snapshot: dict,
    ingestion_overrides: dict | None = None,
) -> dict[str, Any]:
    await _require_experiment(db, experiment_id)
    existing = await exp_repo.list_trials(db, experiment_id)
    variant_count = sum(1 for t in existing if not t.is_baseline)
    if variant_count >= MAX_VARIANTS_PER_EXPERIMENT:
        raise HTTPException(
            status_code=409,
            detail=f"An experiment can have at most {MAX_VARIANTS_PER_EXPERIMENT} variants.",
        )
    t = await exp_repo.create_trial(
        db,
        experiment_id=experiment_id,
        name=name,
        workspace_config_snapshot=workspace_config_snapshot,
        is_baseline=False,
        ingestion_overrides=ingestion_overrides or None,
    )
    await db.commit()
    return _trial_response(t)


async def update_trial(
    db: AsyncSession,
    *,
    experiment_id: uuid.UUID,
    trial_id: uuid.UUID,
    name: str | None = None,
    workspace_config_snapshot: dict | None = None,
    ingestion_overrides: dict | None = None,
) -> dict[str, Any]:
    exp = await _require_experiment(db, experiment_id)
    # A trial's config may only change before the experiment runs — once it has
    # run, its snapshot is the provenance for the recorded results.
    if exp.status != "draft":
        raise HTTPException(
            status_code=409,
            detail="Trials can only be edited while the experiment is a draft.",
        )
    trial = await exp_repo.get_trial(db, trial_id)
    if trial is None or trial.experiment_id != experiment_id:
        raise HTTPException(status_code=404, detail="Trial not found")
    if trial.is_baseline and workspace_config_snapshot is not None:
        raise HTTPException(
            status_code=400,
            detail="The baseline trial's config can't be edited.",
        )
    updated = await exp_repo.update_trial(
        db,
        trial_id,
        name=name,
        workspace_config_snapshot=workspace_config_snapshot,
        ingestion_overrides=ingestion_overrides,
    )
    await db.commit()
    return _trial_response(updated)


async def delete_trial(
    db: AsyncSession, *, experiment_id: uuid.UUID, trial_id: uuid.UUID,
) -> None:
    await _require_experiment(db, experiment_id)
    await exp_repo.delete_trial(db, trial_id)
    await db.commit()


async def start_run(
    db: AsyncSession,
    *,
    experiment_id: uuid.UUID,
    current_user: dict[str, Any],
) -> dict[str, Any]:
    exp = await _require_experiment(db, experiment_id)
    if exp.status == "running":
        raise HTTPException(status_code=409, detail="Experiment is already running")
    questions = await exp_repo.list_questions(db, experiment_id)
    trials = await exp_repo.list_trials(db, experiment_id)
    if len(questions) < 1:
        raise HTTPException(status_code=409, detail="Add at least one eval question")
    if len(trials) < 2:
        raise HTTPException(status_code=409, detail="Define at least two trials to compare")

    # Reset prior results so a re-run starts clean.
    await exp_repo.update_experiment_status(db, experiment_id, status="running")
    await db.commit()

    # Fire-and-forget background task; the UI polls /status. The orchestrator
    # owns its own sessions, so it is safe to detach from this request.
    asyncio.create_task(run_experiment(experiment_id, current_user))
    return {"status": "running"}


async def get_status(db: AsyncSession, experiment_id: uuid.UUID) -> dict[str, Any]:
    exp = await _require_experiment(db, experiment_id)
    trials = await exp_repo.list_trials(db, experiment_id)
    questions = await exp_repo.list_questions(db, experiment_id)
    total = len(questions)
    trial_status = []
    for t in trials:
        results = await exp_repo.list_results_for_trial(db, t.id)
        trial_status.append({
            "trial_id": str(t.id),
            "name": t.name,
            "status": t.status,
            "done": len(results),
            "total": total,
        })
    return {"status": exp.status, "trials": trial_status}


async def get_results(db: AsyncSession, experiment_id: uuid.UUID) -> dict[str, Any]:
    exp = await _require_experiment(db, experiment_id)
    questions = await exp_repo.list_questions(db, experiment_id)
    trials = await exp_repo.list_trials(db, experiment_id)
    trials_payload = []
    for t in trials:
        results = await exp_repo.list_results_for_trial(db, t.id)
        tp = _trial_response(t)
        tp["results"] = [_result_response(r) for r in results]
        trials_payload.append(tp)
    return {
        "experiment": _experiment_response(exp),
        "questions": [_question_response(q) for q in questions],
        "trials": trials_payload,
    }


async def export_results_xlsx(
    db: AsyncSession, experiment_id: uuid.UUID,
) -> tuple[bytes, str]:
    """Build an .xlsx of the eval questions with each trial's answer flattened
    onto a single row per question (one answer column per trial). Returns the
    workbook bytes and a suggested download filename.

    Mirrors the flatten-by-question shape of::

        SELECT q.id, q.question, q.reference_answer,
               jsonb_object_agg(t.trial_id, t.answer) AS answers_by_trial
        FROM app.experiment_question q
        JOIN app.experiment_trial_result t ON q.id = t.question_id
        GROUP BY q.id, q.question, q.reference_answer;

    except the per-trial answers become named columns (trial name) so the sheet
    is readable. Trials are capped at 10 variants + baseline by the experiment.
    """
    exp = await _require_experiment(db, experiment_id)
    questions = await exp_repo.list_questions(db, experiment_id)
    trials = await exp_repo.list_trials(db, experiment_id)

    # trial_id -> {question_id: answer}
    answers_by_trial: dict[uuid.UUID, dict[uuid.UUID, str]] = {}
    for t in trials:
        results = await exp_repo.list_results_for_trial(db, t.id)
        answers_by_trial[t.id] = {r.question_id: r.answer for r in results}

    wb = Workbook()
    ws = wb.active
    ws.title = "Results"
    header = ["question_id", "question", "reference_answer"]
    for t in trials:
        header.append(f"{t.name} (base)" if t.is_baseline else t.name)
    ws.append(header)
    for q in questions:
        row: list[Any] = [str(q.id), q.question, q.reference_answer or ""]
        for t in trials:
            row.append(answers_by_trial.get(t.id, {}).get(q.id, ""))
        ws.append(row)

    # --- Cell styling --------------------------------------------------------
    # Header: accented fill (brand green) with contrasting white text; body:
    # every cell top-aligned and set to wrap so long answers flow onto multiple
    # lines instead of stretching the column.
    header_fill = PatternFill("solid", fgColor="1D6F42")
    header_font = Font(bold=True, color="FFFFFF")
    header_align = Alignment(vertical="top", horizontal="left", wrap_text=True)
    body_align = Alignment(vertical="top", wrap_text=True)

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = header_align
    for row_cells in ws.iter_rows(min_row=2):
        for cell in row_cells:
            cell.alignment = body_align

    # Column widths: fit each column's content within a readable band. With
    # wrap enabled, long text wraps rather than forcing an unusably wide column.
    min_width, max_width = 14, 60
    col_widths: list[int] = []
    for idx, col_cells in enumerate(ws.columns, start=1):
        longest = max(
            (len(str(c.value)) for c in col_cells if c.value is not None),
            default=0,
        )
        width = max(min_width, min(longest + 2, max_width))
        ws.column_dimensions[get_column_letter(idx)].width = width
        col_widths.append(width)

    # Row heights: size each body row to its wrapped content but cap it at 10
    # lines so a very long answer can't produce an enormous row. Lines per cell
    # are estimated from the text length against the column width (plus any
    # explicit newlines). The header row keeps its default (auto) height.
    line_height = 15.0  # points per line at the default 11pt font
    max_lines = 10
    for row_cells in ws.iter_rows(min_row=2):
        lines = 1
        for cell, width in zip(row_cells, col_widths):
            if cell.value is None:
                continue
            chars_per_line = max(1, int(width))
            cell_lines = sum(
                max(1, math.ceil(len(seg) / chars_per_line))
                for seg in str(cell.value).split("\n")
            )
            lines = max(lines, cell_lines)
        ws.row_dimensions[row_cells[0].row].height = min(lines, max_lines) * line_height

    buf = io.BytesIO()
    wb.save(buf)

    slug = re.sub(r"[^\w\-]+", "_", (exp.name or "experiment")).strip("_") or "experiment"
    return buf.getvalue(), f"{slug}_results.xlsx"


async def pick_champion(
    db: AsyncSession, *, experiment_id: uuid.UUID, trial_id: uuid.UUID,
) -> dict[str, Any]:
    exp = await _require_experiment(db, experiment_id)
    trial = await exp_repo.get_trial(db, trial_id)
    if trial is None or trial.experiment_id != exp.id:
        raise HTTPException(status_code=404, detail="Trial not found for this experiment")
    await exp_repo.set_champion(db, experiment_id, trial_id)
    await db.commit()
    return {"champion_trial_id": str(trial_id)}


async def actualize_champion(
    db: AsyncSession, *, experiment_id: uuid.UUID, enable_mlflow: bool = False,
    reingest_data: bool = False,
) -> dict[str, Any]:
    exp = await _require_experiment(db, experiment_id)
    if exp.champion_trial_id is None:
        raise HTTPException(status_code=409, detail="Pick a champion before actualizing")
    trial = await exp_repo.get_trial(db, exp.champion_trial_id)
    if trial is None:
        raise HTTPException(status_code=404, detail="Champion trial not found")

    # Capture the live workspace state before touching anything, so
    # restore_base_config can undo this actualize exactly — including the
    # prompt links and skill links the config snapshot doesn't cover.
    ws_row = (await db.execute(
        select(Workspace).where(Workspace.id == exp.workspace_id)
    )).scalar_one_or_none()
    prompt_links = await repo.list_workspace_prompt_store_links(db, exp.workspace_id)
    live_skills = await repo.list_workspace_skills(db, exp.workspace_id)
    live_llm_links = await repo.list_workspace_llm_provider_links(db, exp.workspace_id)
    pre_snapshot: dict[str, Any] = {
        "config": await repo.get_latest_workspace_config_dict(db, exp.workspace_id),
        "prompt_links": [
            {"prompt_store_id": str(l.prompt_store_id), "prompt_type": l.prompt_type}
            for l in prompt_links
        ],
        "skill_ids": [str(s.id) for s in live_skills],
        "llm_provider_links": [
            {"llm_provider_id": str(l.llm_provider_id), "is_default": bool(l.is_default)}
            for l in live_llm_links
        ],
        "config_layout": ws_row.config_layout
        if ws_row is not None and isinstance(ws_row.config_layout, dict)
        else None,
    }

    # Champion carried ingestion (chunker) overrides → write them onto the
    # live RAG pipeline's IngestionConfig so the next ingest uses them. The
    # prior configs are snapshotted so restore_base_config can put them back
    # (the config, not the data — a re-ingest is not undoable).
    ingestion_overrides = dict(trial.ingestion_overrides or {})
    prior_ingestion_configs: dict[str, Any] = {}
    reingest_data_source_ids: list[str] = []
    for ds_id_str, patch in ingestion_overrides.items():
        try:
            ds_id = uuid.UUID(str(ds_id_str))
        except (TypeError, ValueError):
            continue
        chunker_patch = (patch or {}).get("chunker") if isinstance(patch, dict) else None
        if not isinstance(chunker_patch, dict):
            continue
        ings = await repo.list_ingestions_by_data_source_id(db, ds_id)
        rag_ing = next((i for i in ings if i.kind == "rag"), None)
        if rag_ing is None:
            continue
        current_cfg = await repo.get_latest_ingestion_config_dict(db, rag_ing.id)
        prior_ingestion_configs[str(rag_ing.id)] = dict(current_cfg)
        next_cfg = dict(current_cfg)
        next_cfg["chunker"] = {**(current_cfg.get("chunker") or {}), **chunker_patch}
        await repo.write_ingestion_config(db, rag_ing.id, next_cfg)
        if reingest_data:
            reingest_data_source_ids.append(str(ds_id))
    if prior_ingestion_configs:
        pre_snapshot["ingestion_configs"] = prior_ingestion_configs

    exp.pre_actualize_snapshot = pre_snapshot

    config = dict(trial.workspace_config_snapshot or {})

    # The __experiment_overrides__ block is a runtime-only namespace (prompts,
    # skills) the runner reads during a trial — it is NOT live workspace config
    # and must not be written back. Pull it out and translate the parts that
    # map to real workspace state (skill links) into actual changes.
    overrides = experiment_overrides.get_overrides(config)
    config.pop(experiment_overrides.OVERRIDE_KEY, None)

    # Strip the experiment-forced MLflow flag unless the admin opts in, so
    # actualizing doesn't silently flip live tracing on.
    if not enable_mlflow and isinstance(config.get("mlflow"), dict):
        mlflow_block = dict(config["mlflow"])
        mlflow_block.pop("enabled", None)
        if mlflow_block:
            config["mlflow"] = mlflow_block
        else:
            config.pop("mlflow", None)

    await repo.write_workspace_config(db, exp.workspace_id, config)

    # Skill override → rewrite the workspace's skill links to the enabled
    # subset, so the builder canvas reflects the champion. Only when the trial
    # actually overrode skills (key present); otherwise leave links untouched.
    if "enabled_skill_ids" in overrides:
        enabled_ids = {str(s) for s in (overrides.get("enabled_skill_ids") or [])}
        skill_ids: list[uuid.UUID] = []
        for raw in enabled_ids:
            try:
                skill_ids.append(uuid.UUID(str(raw)))
            except (TypeError, ValueError):
                continue
        await repo.set_workspace_skill_links(db, exp.workspace_id, skill_ids)
        # The builder canvas renders from config_layout, not the links — prune
        # the disabled skill nodes (and any edges referencing them) so the
        # designer matches the actualized skill set. ws_row was queried through
        # this session above (get_workspace_by_id returns a cached/detached
        # instance, whose mutations would not be persisted).
        if ws_row is not None and isinstance(ws_row.config_layout, dict):
            ws_row.config_layout = _prune_skill_nodes(ws_row.config_layout, enabled_ids)

    # LLM-provider override → make the champion's provider the workspace
    # default so live chat runs with it. The provider is linked if it wasn't
    # already; all other links have their default flag cleared.
    if overrides.get("llm_provider_id"):
        try:
            champion_provider_id = uuid.UUID(str(overrides["llm_provider_id"]))
        except (TypeError, ValueError):
            champion_provider_id = None
        if champion_provider_id is not None:
            links = await repo.list_workspace_llm_provider_links(db, exp.workspace_id)
            linked_ids = {l.llm_provider_id for l in links}
            for l in links:
                l.is_default = l.llm_provider_id == champion_provider_id
            if champion_provider_id not in linked_ids:
                db.add(WorkspaceLlmProvider(
                    workspace_id=exp.workspace_id,
                    llm_provider_id=champion_provider_id,
                    is_default=True,
                ))

    # Prompt overrides → materialize as real prompt rows. At runtime the
    # system/preamble/classifier prompts are the join of the workspace's
    # linked prompts of that type, so replacing the links with one prompt
    # holding the override text makes the live workspace resolve exactly
    # what the winning trial ran with. Existing prompt rows are left alone
    # (they may be shared with other workspaces) — only the links move.
    # An explicitly empty override means "run without this prompt": the
    # links of that type are removed and nothing is added.
    for field, prompt_type in (
        ("system_prompt", "system"),
        ("preamble", "preamble"),
        ("classifier_prompt", "classifier"),
    ):
        if field not in overrides:
            continue
        raw = overrides.get(field)
        prompt_text = str(raw) if raw is not None else ""
        await db.execute(
            delete(WorkspacePromptStore).where(
                WorkspacePromptStore.workspace_id == exp.workspace_id,
                WorkspacePromptStore.prompt_type == prompt_type,
            )
        )
        if not prompt_text.strip():
            continue
        prompt_row = PromptStore(
            domain="Experiments",
            title=f"{exp.name} · champion {prompt_type}"[:64],
            prompt_text=prompt_text,
        )
        db.add(prompt_row)
        await db.flush()  # populate the server-generated prompt id
        db.add(WorkspacePromptStore(
            workspace_id=exp.workspace_id,
            prompt_store_id=prompt_row.id,
            prompt_type=prompt_type,
        ))

    await exp_repo.update_experiment_status(db, experiment_id, status="actualized")
    await db.commit()
    repo.invalidate_workspace(exp.workspace_id)
    return {
        "status": "actualized",
        "champion_trial_id": str(trial.id),
        "workspace_id": str(exp.workspace_id),
        # Champion's MLflow rollup run — tagged by the router as a background
        # task. MLflow's client is synchronous/blocking with long retry
        # backoff, so tagging inline here would stall the event loop (and hang
        # the actualize request) whenever the tracking server is slow.
        "champion_mlflow_run_id": trial.mlflow_run_id,
        # Sources whose live chunker config was updated from the champion.
        "ingestion_config_applied": sorted(ingestion_overrides.keys()),
        # Sources the router should re-ingest in the background (subset of
        # the above; empty unless the caller asked for reingest_data).
        "reingest_data_source_ids": reingest_data_source_ids,
    }


async def restore_base_config(
    db: AsyncSession, *, experiment_id: uuid.UUID,
) -> dict[str, Any]:
    """Undo an actualize: put the workspace back to the exact state captured
    when the champion was actualized (config, prompt links, skill links,
    builder layout) and drop the experiment back to ``completed`` so a
    champion can be actualized again. Consumes the snapshot."""
    exp = await _require_experiment(db, experiment_id)
    if exp.status != "actualized":
        raise HTTPException(status_code=409, detail="Experiment is not actualized")
    snap = exp.pre_actualize_snapshot if isinstance(exp.pre_actualize_snapshot, dict) else None
    if not snap:
        raise HTTPException(
            status_code=409,
            detail="No pre-actualize snapshot recorded for this experiment",
        )

    await repo.write_workspace_config(db, exp.workspace_id, dict(snap.get("config") or {}))

    # Ingestion configs changed by the champion's chunker overrides go back
    # to their captured state. Data re-ingested under the champion's chunker
    # is NOT rebuilt here — only the config is restored.
    for ing_id_str, cfg in (snap.get("ingestion_configs") or {}).items():
        try:
            ing_id = uuid.UUID(str(ing_id_str))
        except (TypeError, ValueError):
            continue
        if isinstance(cfg, dict):
            await repo.write_ingestion_config(db, ing_id, cfg)

    # Prompt links: full replace with the captured set (the snapshot holds
    # every link, all types). Prompt rows created by actualize stay in the
    # library; only the links move back.
    await db.execute(
        delete(WorkspacePromptStore).where(
            WorkspacePromptStore.workspace_id == exp.workspace_id,
        )
    )
    for link in snap.get("prompt_links") or []:
        if not isinstance(link, dict):
            continue
        try:
            pid = uuid.UUID(str(link.get("prompt_store_id")))
        except (TypeError, ValueError):
            continue
        db.add(WorkspacePromptStore(
            workspace_id=exp.workspace_id,
            prompt_store_id=pid,
            prompt_type=str(link.get("prompt_type") or "system"),
        ))

    skill_ids: list[uuid.UUID] = []
    for raw in snap.get("skill_ids") or []:
        try:
            skill_ids.append(uuid.UUID(str(raw)))
        except (TypeError, ValueError):
            continue
    await repo.set_workspace_skill_links(db, exp.workspace_id, skill_ids)

    # LLM provider links: full replace with the captured set (only present when
    # the actualize touched providers). Restores which provider is default.
    llm_links_snap = snap.get("llm_provider_links")
    if isinstance(llm_links_snap, list):
        await db.execute(
            delete(WorkspaceLlmProvider).where(
                WorkspaceLlmProvider.workspace_id == exp.workspace_id,
            )
        )
        for link in llm_links_snap:
            if not isinstance(link, dict):
                continue
            try:
                pid = uuid.UUID(str(link.get("llm_provider_id")))
            except (TypeError, ValueError):
                continue
            db.add(WorkspaceLlmProvider(
                workspace_id=exp.workspace_id,
                llm_provider_id=pid,
                is_default=bool(link.get("is_default")),
            ))

    layout = snap.get("config_layout")
    if isinstance(layout, dict):
        ws_row = (await db.execute(
            select(Workspace).where(Workspace.id == exp.workspace_id)
        )).scalar_one_or_none()
        if ws_row is not None:
            ws_row.config_layout = layout

    exp.pre_actualize_snapshot = None
    await exp_repo.update_experiment_status(db, experiment_id, status="completed")
    await db.commit()
    repo.invalidate_workspace(exp.workspace_id)
    return {"status": "completed"}


def _prune_skill_nodes(
    layout: dict[str, Any], enabled_skill_ids: set[str],
) -> dict[str, Any]:
    """Return a copy of the builder ``config_layout`` with skill nodes whose
    ref_id is NOT in ``enabled_skill_ids`` removed, plus any edges that
    reference those removed nodes (as source or target). Non-skill nodes are
    untouched."""
    nodes = layout.get("nodes")
    if not isinstance(nodes, list):
        return layout
    removed_ids: set[str] = set()
    kept_nodes: list[Any] = []
    for n in nodes:
        if (
            isinstance(n, dict)
            and n.get("type") == "skill"
            and str(n.get("ref_id")) not in enabled_skill_ids
        ):
            removed_ids.add(str(n.get("id")))
            continue
        kept_nodes.append(n)

    edges = layout.get("edges")
    kept_edges: list[Any] = []
    if isinstance(edges, list):
        for e in edges:
            if isinstance(e, dict) and (
                str(e.get("source")) in removed_ids
                or str(e.get("target")) in removed_ids
                or str(e.get("target_node_id")) in removed_ids
            ):
                continue
            kept_edges.append(e)

    out = dict(layout)
    out["nodes"] = kept_nodes
    if isinstance(edges, list):
        out["edges"] = kept_edges
    return out


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _require_experiment(db: AsyncSession, experiment_id: uuid.UUID):
    exp = await exp_repo.get_experiment(db, experiment_id)
    if exp is None:
        raise HTTPException(status_code=404, detail="Experiment not found")
    return exp


def _user_id(current_user: dict[str, Any]) -> uuid.UUID | None:
    sub = current_user.get("sub")
    if not sub:
        return None
    try:
        return uuid.UUID(str(sub))
    except (TypeError, ValueError):
        return None
