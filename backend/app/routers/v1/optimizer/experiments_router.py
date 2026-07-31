"""Optimizer experiments routes (Phase 2): define config experiments for a
workspace, run trials, compare, and actualize a champion. Mounted on the
optimizer router under ``/optimizer/experiments``. All routes require role >= 2.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....core.logger import get_logger
from ....experiments import mlflow_log
from ....ingestion.orchestrator import run_pipelines
from ..prefect import service as prefect_svc
from . import experiments_service as svc

logger = get_logger("OPTIMIZER/EXPERIMENTS")

# Mounted under the optimizer router (prefix "/optimizer"), so this prefix is
# relative — final paths are /optimizer/experiments/...
router = APIRouter(prefix="/experiments", tags=["optimizer", "experiments"])


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------

class CreateExperimentRequest(BaseModel):
    workspace_id: uuid.UUID
    name: str
    description: str | None = None
    judge_provider_id: uuid.UUID | None = None


class AddQuestionRequest(BaseModel):
    question: str
    reference_answer: str | None = None


class AddTrialRequest(BaseModel):
    name: str
    workspace_config_snapshot: dict[str, Any]
    # Ingestion variants (#2): {data_source_id: {chunker: {...}}}. Optional.
    ingestion_overrides: dict[str, Any] | None = None


class UpdateTrialRequest(BaseModel):
    name: str | None = None
    workspace_config_snapshot: dict[str, Any] | None = None
    ingestion_overrides: dict[str, Any] | None = None


class ChampionRequest(BaseModel):
    trial_id: uuid.UUID


class ActualizeRequest(BaseModel):
    enable_mlflow: bool = False
    # Also re-ingest the data sources whose chunker the champion overrode.
    # The live rag/graph index of those sources is rebuilt (destructive).
    reingest_data: bool = False


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("")
async def create_experiment(
    body: CreateExperimentRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.create_experiment(
        db,
        workspace_id=body.workspace_id,
        name=body.name,
        description=body.description,
        judge_provider_id=body.judge_provider_id,
        current_user=current_user,
    )


@router.get("")
async def list_experiments(
    workspace_id: uuid.UUID | None = Query(default=None),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> list[dict[str, Any]]:
    return await svc.list_experiments(db, workspace_id=workspace_id)


@router.get("/{experiment_id}")
async def get_experiment(
    experiment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.get_experiment_detail(db, experiment_id)


@router.delete("/{experiment_id}", status_code=204)
async def delete_experiment(
    experiment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> None:
    await svc.delete_experiment(db, experiment_id)


@router.post("/{experiment_id}/questions")
async def add_question(
    experiment_id: uuid.UUID,
    body: AddQuestionRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.add_question(
        db,
        experiment_id=experiment_id,
        question=body.question,
        reference_answer=body.reference_answer,
    )


@router.post("/{experiment_id}/questions/import")
async def import_questions(
    experiment_id: uuid.UUID,
    file: UploadFile = File(...),
    skip_first_row: bool = Form(False),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    """Import an .xlsx ground-truth sheet (col A = question, col B = answer)
    into the experiment's eval questions."""
    content = await file.read()
    return await svc.import_questions(
        db,
        experiment_id=experiment_id,
        file_bytes=content,
        skip_first_row=skip_first_row,
    )


@router.delete("/{experiment_id}/questions/{question_id}", status_code=204)
async def delete_question(
    experiment_id: uuid.UUID,
    question_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> None:
    await svc.delete_question(db, experiment_id=experiment_id, question_id=question_id)


@router.post("/{experiment_id}/trials")
async def add_trial(
    experiment_id: uuid.UUID,
    body: AddTrialRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.add_trial(
        db,
        experiment_id=experiment_id,
        name=body.name,
        workspace_config_snapshot=body.workspace_config_snapshot,
        ingestion_overrides=body.ingestion_overrides,
    )


@router.patch("/{experiment_id}/trials/{trial_id}")
async def update_trial(
    experiment_id: uuid.UUID,
    trial_id: uuid.UUID,
    body: UpdateTrialRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.update_trial(
        db,
        experiment_id=experiment_id,
        trial_id=trial_id,
        name=body.name,
        workspace_config_snapshot=body.workspace_config_snapshot,
        ingestion_overrides=body.ingestion_overrides,
    )


@router.delete("/{experiment_id}/trials/{trial_id}", status_code=204)
async def delete_trial(
    experiment_id: uuid.UUID,
    trial_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> None:
    await svc.delete_trial(db, experiment_id=experiment_id, trial_id=trial_id)


@router.post("/{experiment_id}/run")
async def run_experiment(
    experiment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.start_run(db, experiment_id=experiment_id, current_user=current_user)


@router.get("/{experiment_id}/status")
async def experiment_status(
    experiment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.get_status(db, experiment_id)


@router.get("/{experiment_id}/results")
async def experiment_results(
    experiment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.get_results(db, experiment_id)


@router.get("/{experiment_id}/results/export")
async def export_results(
    experiment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> Response:
    """Download the eval questions + per-trial answers as an .xlsx, flattened
    to one row per question with an answer column per trial."""
    content, filename = await svc.export_results_xlsx(db, experiment_id)
    return Response(
        content=content,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{experiment_id}/champion")
async def pick_champion(
    experiment_id: uuid.UUID,
    body: ChampionRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.pick_champion(
        db, experiment_id=experiment_id, trial_id=body.trial_id,
    )


@router.post("/{experiment_id}/actualize")
async def actualize_champion(
    experiment_id: uuid.UUID,
    body: ActualizeRequest,
    background: BackgroundTasks,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    result = await svc.actualize_champion(
        db, experiment_id=experiment_id, enable_mlflow=body.enable_mlflow,
        reingest_data=body.reingest_data,
    )
    # Tag the champion's MLflow run out-of-band. MLflow's client does blocking
    # HTTP with long retry backoff, so doing this inline would stall the event
    # loop (freezing the whole backend and hanging this request) whenever the
    # tracking server is slow or unreachable. Starlette runs sync background
    # tasks in a threadpool after the response is sent, so it can't block us.
    champion_run_id = result.pop("champion_mlflow_run_id", None)
    if champion_run_id:
        background.add_task(mlflow_log.tag_champion, champion_run_id)
    # Champion had chunker overrides and the caller opted into a data
    # rebuild: re-ingest each affected source with the policy forced to
    # 'reingest' so existing documents are replaced. Preferred path is the
    # source's managed Prefect deployment (the run then shows up on the
    # pipelines page with a full trace, exactly like a normal ingest); when
    # the source has no deployment — or Prefect is unreachable — fall back
    # to an in-process background run so the rebuild still happens.
    reingest_runs: dict[str, dict[str, str]] = {}
    workspace_id_raw = result.get("workspace_id")
    workspace_uuid = uuid.UUID(workspace_id_raw) if workspace_id_raw else None
    for ds_id_str in result.get("reingest_data_source_ids") or []:
        ds_id = uuid.UUID(ds_id_str)
        flow_run_id: uuid.UUID | None = None
        try:
            flow_run_id = await prefect_svc.run_ingestion_deployment_for_data_source(
                db, data_source_id=ds_id, workspace_id=workspace_uuid,
                force_reingest=True,
            )
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"actualize: Prefect re-ingest trigger failed for {ds_id}: {exc!r}; "
                "falling back to in-process run"
            )
        if flow_run_id is not None:
            reingest_runs[ds_id_str] = {"mode": "prefect", "run_id": str(flow_run_id)}
        else:
            logger.log(
                f"actualize: no Prefect deployment found for data_source {ds_id}; "
                "re-ingesting via in-process background task",
                level="warning",
            )
            run_id = uuid.uuid4()
            background.add_task(
                _reingest_data_source, ds_id,
                run_id=run_id, workspace_id=workspace_uuid,
            )
            reingest_runs[ds_id_str] = {"mode": "background", "run_id": str(run_id)}
    result["reingest_runs"] = reingest_runs
    return result


async def _reingest_data_source(
    data_source_id: uuid.UUID,
    *,
    run_id: uuid.UUID,
    workspace_id: uuid.UUID | None,
) -> None:
    try:
        result = await run_pipelines(
            data_source_id, run_id=run_id, workspace_id=workspace_id,
            force_reingest=True,
        )
        logger.log(
            f"actualize re-ingest complete for {data_source_id}: {result.as_dict()}"
        )
    except Exception as exc:  # noqa: BLE001
        logger.log(f"actualize re-ingest failed for {data_source_id}: {exc!r}")


@router.post("/{experiment_id}/restore")
async def restore_base_config(
    experiment_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
) -> dict[str, Any]:
    return await svc.restore_base_config(db, experiment_id=experiment_id)
