import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....core.logger import get_logger
from ....ingestion.orchestrator import run_pipelines
from ....orm.models.llm import EmbeddingProvider, LlmProvider
from ....orm.pydantic.documents import (
    DocumentResponse,
    IngestionLogResponse,
    IngestJobResponse,
    IngestRequest,
)
from ....orm.repository import database as repo
from .service import get_data_source_or_404, list_documents, list_ingestion_logs

logger = get_logger("INGEST/ROUTER")

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


@router.post(
    "/data-sources/{data_source_id}/ingest",
    response_model=IngestJobResponse,
    status_code=202,
)
async def trigger_ingest(
    data_source_id: uuid.UUID,
    body: IngestRequest,
    background: BackgroundTasks,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await get_data_source_or_404(db, data_source_id)
    ingestions = await repo.list_ingestions_by_data_source_id(db, data_source_id)
    if not ingestions:
        raise HTTPException(
            status_code=409,
            detail=(
                f"No Ingestion configured for data_source {data_source_id}. "
                "Create one via POST /ingestions before triggering ingest."
            ),
        )

    rag_ingestion = next((i for i in ingestions if i.kind == "rag"), None)
    graph_ingestion = next((i for i in ingestions if i.kind == "graph"), None)

    # Runtime overrides: route by kind. embedding_provider_id targets the rag
    # ingestion; llm_provider_id targets the graph ingestion. If the relevant
    # kind isn't configured on this DataSource, the override is logged and
    # ignored rather than failing the call.
    overrides_applied = False
    if body.embedding_provider_id is not None:
        if rag_ingestion is None:
            logger.log(
                f"trigger: ignoring embedding_provider_id override "
                f"({body.embedding_provider_id}) — no rag ingestion on "
                f"data_source {data_source_id}"
            )
        else:
            exists = (await db.execute(
                select(EmbeddingProvider.id).where(
                    EmbeddingProvider.id == body.embedding_provider_id,
                )
            )).scalar_one_or_none()
            if exists is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown embedding_provider_id: {body.embedding_provider_id}",
                )
            rag_ingestion.embedding_provider_id = body.embedding_provider_id
            overrides_applied = True
    if body.llm_provider_id is not None:
        if graph_ingestion is None:
            logger.log(
                f"trigger: ignoring llm_provider_id override "
                f"({body.llm_provider_id}) — no graph ingestion on "
                f"data_source {data_source_id}"
            )
        else:
            exists = (await db.execute(
                select(LlmProvider.id).where(LlmProvider.id == body.llm_provider_id)
            )).scalar_one_or_none()
            if exists is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown llm_provider_id: {body.llm_provider_id}",
                )
            graph_ingestion.llm_provider_id = body.llm_provider_id
            overrides_applied = True

    if rag_ingestion is not None and rag_ingestion.embedding_provider_id is None:
        raise HTTPException(
            status_code=422,
            detail="embedding_provider_id is required for kind='rag'",
        )
    if graph_ingestion is not None and graph_ingestion.llm_provider_id is None:
        raise HTTPException(
            status_code=422,
            detail="llm_provider_id is required for kind='graph'",
        )

    if overrides_applied:
        await db.commit()

    # Run identity: prefer Prefect's flow_run_id so all log rows for this run
    # share it; otherwise mint one. job_id mirrors run_id so the caller can
    # correlate the 202 response with the ingestion_log rows.
    run_id = body.flow_run_id or uuid.uuid4()
    job_id = run_id
    background.add_task(
        _run_orchestrator,
        data_source_id,
        run_id=run_id,
        workspace_id=body.workspace_id,
    )
    return IngestJobResponse(
        job_id=job_id,
        data_source_id=data_source_id,
        status="started",
    )


@router.get(
    "/data-sources/{data_source_id}/documents",
    response_model=list[DocumentResponse],
)
async def list_data_source_documents(
    data_source_id: uuid.UUID,
    collection_id: uuid.UUID | None = None,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await get_data_source_or_404(db, data_source_id)
    return await list_documents(db, data_source_id=data_source_id, collection_id=collection_id)


@router.get(
    "/documents/{document_id}/logs",
    response_model=list[IngestionLogResponse],
)
async def list_document_ingestion_logs(
    document_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_ingestion_logs(db, document_id)


async def _run_orchestrator(
    data_source_id: uuid.UUID,
    *,
    run_id: uuid.UUID,
    workspace_id: uuid.UUID | None,
) -> None:
    try:
        result = await run_pipelines(
            data_source_id, run_id=run_id, workspace_id=workspace_id,
        )
        logger.log(f"ingest complete for {data_source_id}: {result.as_dict()}")
    except Exception as exc:  # noqa: BLE001
        logger.log(f"ingest failed for {data_source_id}: {exc!r}")
