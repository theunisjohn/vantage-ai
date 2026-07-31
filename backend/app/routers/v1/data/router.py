import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....orm.pydantic.data import (
    CreateDataConnectorRequest,
    CreateDataSourceRequest,
    CreateDocumentCollectionRequest,
    DataConnectorCatalogueEntry,
    DataConnectorResponse,
    DataSourceResponse,
    DocumentCollectionResponse,
    TrainSqlSkillRequest,
    TrainSqlSkillResponse,
    UpdateDataConnectorRequest,
    UpdateDataSourceRequest,
    UpdateDocumentCollectionRequest,
)
from .service import (
    create_data_connector,
    create_data_source,
    create_document_collection,
    delete_data_connector,
    delete_data_source,
    delete_document_collection,
    get_data_connector,
    get_data_source,
    list_connector_catalogue,
    list_data_connectors,
    list_data_sources,
    list_document_collections,
    train_sql_skill_endpoint,
    update_data_connector,
    update_data_source,
    update_document_collection,
)

router = APIRouter(prefix="/data", tags=["data"])


@router.get("/catalogue", response_model=list[DataConnectorCatalogueEntry])
async def list_catalogue(
    current_user: dict = Depends(require_minimum_role(3)),
):
    """Every supported data-connector definition from data_connector_registry.json.

    Used by the connector- and data-source-creation UIs to render the right
    credential and config fields per vendor, distinguish location keys
    (`data_source.location_config.fields`) from behavior knobs
    (`required_config_fields` / `optional_config_fields`), and surface allowed
    file types.
    """
    return list_connector_catalogue()


@router.post("/connectors", response_model=DataConnectorResponse, status_code=201)
async def create_connector(
    body: CreateDataConnectorRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_data_connector(
        db,
        name=body.name,
        vendor=body.vendor,
        identifier=body.identifier,
        config=body.config,
    )


@router.get("/connectors", response_model=list[DataConnectorResponse])
async def list_connectors(
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_data_connectors(db)


@router.get("/connectors/{connector_id}", response_model=DataConnectorResponse)
async def get_connector(
    connector_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_data_connector(db, connector_id)


@router.patch("/connectors/{connector_id}", response_model=DataConnectorResponse)
async def update_connector(
    connector_id: uuid.UUID,
    body: UpdateDataConnectorRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_data_connector(
        db,
        connector_id,
        name=body.name,
        vendor=body.vendor,
        identifier=body.identifier,
        config=body.config,
    )


@router.delete("/connectors/{connector_id}", status_code=204)
async def delete_connector(
    connector_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_data_connector(db, connector_id)


@router.post("/sources", response_model=DataSourceResponse, status_code=201)
async def create_source(
    body: CreateDataSourceRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_data_source(
        db,
        name=body.name,
        data_connector_id=body.data_connector_id,
        config=body.config,
    )


@router.get("/sources", response_model=list[DataSourceResponse])
async def list_sources(
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_data_sources(db)


@router.get("/sources/{data_source_id}", response_model=DataSourceResponse)
async def get_source(
    data_source_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_data_source(db, data_source_id)


@router.patch("/sources/{data_source_id}", response_model=DataSourceResponse)
async def update_source(
    data_source_id: uuid.UUID,
    body: UpdateDataSourceRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_data_source(
        db,
        data_source_id,
        name=body.name,
        data_connector_id=body.data_connector_id,
        config=body.config,
    )


@router.delete("/sources/{data_source_id}", status_code=204)
async def delete_source(
    data_source_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_data_source(db, data_source_id)


@router.get("/collections", response_model=list[DocumentCollectionResponse])
async def list_collections(
    current_user: dict = Depends(require_minimum_role(1)),
    db: AsyncSession = Depends(get_app_db),
):
    """Every document collection plus its current document count.

    Read access mirrors the group-admin role (1) — collection lists are
    referenced by both the group create/edit form and the ingestion
    pipeline designer.
    """
    return await list_document_collections(db)


@router.post(
    "/collections",
    response_model=DocumentCollectionResponse,
    status_code=201,
)
async def create_collection(
    body: CreateDocumentCollectionRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_document_collection(db, name=body.name)


@router.patch(
    "/collections/{collection_id}",
    response_model=DocumentCollectionResponse,
)
async def update_collection(
    collection_id: uuid.UUID,
    body: UpdateDocumentCollectionRequest,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_document_collection(db, collection_id, name=body.name)


@router.delete("/collections/{collection_id}", status_code=204)
async def delete_collection(
    collection_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(3)),
    db: AsyncSession = Depends(get_app_db),
):
    """Delete an empty collection.

    Returns 409 if any documents still reference the collection — caller
    must reassign / delete those documents first.
    """
    await delete_document_collection(db, collection_id)


@router.post(
    "/skills/{skill_id}/train-sql",
    response_model=TrainSqlSkillResponse,
)
async def train_sql_skill_route(
    skill_id: uuid.UUID,
    body: TrainSqlSkillRequest | None = None,
    llm_provider_id: uuid.UUID | None = None,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    """Inspect the SQL skill's configured database, ask the chosen LLM to
    write a context summary, and cache it on the skill so future tool
    descriptions include it. Optional ``llm_provider_id`` query param
    picks the model; omitted ⇒ global default. The optional body carries
    the live form config so unsaved edits (connection string, tables,
    sample count) are honoured for this run without being persisted.
    """
    return await train_sql_skill_endpoint(
        db,
        skill_id=skill_id,
        llm_provider_id=llm_provider_id,
        config_override=(body.config if body else None),
    )
