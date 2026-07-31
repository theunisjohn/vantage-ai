import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....orm.pydantic.ingestion import (
    CreateIngestionRequest,
    IngestionResponse,
    UpdateIngestionRequest,
)
from .management_service import (
    create_ingestion,
    delete_ingestion,
    get_ingestion,
    list_ingestions,
    list_ingestions_for_data_source,
    update_ingestion,
)

router = APIRouter(tags=["ingestion"])


@router.post("/ingestions", response_model=IngestionResponse, status_code=201)
async def create_ingestion_endpoint(
    body: CreateIngestionRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_ingestion(
        db,
        data_source_id=body.data_source_id,
        kind=body.kind,
        name=body.name,
        ingestion_policy=body.ingestion_policy,
        share_prepared_docs=body.share_prepared_docs,
        embedding_provider_id=body.embedding_provider_id,
        llm_provider_id=body.llm_provider_id,
        config=body.config,
        config_layout=body.config_layout,
    )


@router.get("/ingestions", response_model=list[IngestionResponse])
async def list_ingestions_endpoint(
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_ingestions(db)


@router.get("/ingestions/{ingestion_id}", response_model=IngestionResponse)
async def get_ingestion_endpoint(
    ingestion_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_ingestion(db, ingestion_id)


@router.get(
    "/data/sources/{data_source_id}/ingestions",
    response_model=list[IngestionResponse],
)
async def list_ingestions_for_data_source_endpoint(
    data_source_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_ingestions_for_data_source(db, data_source_id)


@router.patch("/ingestions/{ingestion_id}", response_model=IngestionResponse)
async def update_ingestion_endpoint(
    ingestion_id: uuid.UUID,
    body: UpdateIngestionRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_ingestion(
        db,
        ingestion_id,
        name=body.name,
        ingestion_policy=body.ingestion_policy,
        share_prepared_docs=body.share_prepared_docs,
        embedding_provider_id=body.embedding_provider_id,
        llm_provider_id=body.llm_provider_id,
        config=body.config,
        config_layout=body.config_layout,
    )


@router.delete("/ingestions/{ingestion_id}", status_code=204)
async def delete_ingestion_endpoint(
    ingestion_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_ingestion(db, ingestion_id)
