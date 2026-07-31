import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....orm.pydantic.llm import (
    CreateLlmProviderRequest,
    LlmProviderResponse,
    ModelLookupRequest,
    ProviderCatalogueEntry,
    UpdateLlmProviderRequest,
)
from .service import (
    create_llm_provider,
    delete_llm_provider,
    get_llm_provider,
    list_llm_provider_models,
    list_llm_providers,
    list_provider_catalogue,
    lookup_models_for_provider,
    update_llm_provider,
)

router = APIRouter(prefix="/llm", tags=["llm"])


@router.post("/models/lookup", response_model=list[str])
async def lookup_models(
    body: ModelLookupRequest,
    current_user: dict = Depends(require_minimum_role(2)),
):
    """List the models exposed by ``body.provider`` using the credentials in
    ``body`` (raw, not persisted). Used by the create/edit provider UI to
    populate the ``model_name`` dropdown after the user types an API key.
    """
    return await lookup_models_for_provider(
        provider=body.provider,
        type=body.type,
        api_key=body.api_key,
        base_url=body.base_url,
        organization=body.organization,
        project=body.project,
    )


@router.get("/catalogue", response_model=list[ProviderCatalogueEntry])
async def list_catalogue(
    current_user: dict = Depends(require_minimum_role(2)),
):
    """Every supported provider type from llm_providers_registry.json.

    Used by the provider-creation UI to render the right form fields per
    provider, validate `llm_type` against `supported_model_types`, and decide
    whether to expose a model-listing dropdown.
    """
    return list_provider_catalogue()


@router.post("/providers", response_model=LlmProviderResponse, status_code=201)
async def create_provider(
    body: CreateLlmProviderRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_llm_provider(
        db,
        name=body.name,
        provider=body.provider,
        llm_type=body.llm_type,
        is_activated=body.is_activated,
        is_default=body.is_default,
        config=body.config,
    )


@router.get("/providers", response_model=list[LlmProviderResponse])
async def list_providers(
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_llm_providers(db)


@router.get("/providers/{provider_id}", response_model=LlmProviderResponse)
async def get_provider(
    provider_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_llm_provider(db, provider_id)


@router.patch("/providers/{provider_id}", response_model=LlmProviderResponse)
async def update_provider(
    provider_id: uuid.UUID,
    body: UpdateLlmProviderRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_llm_provider(
        db,
        provider_id,
        name=body.name,
        provider=body.provider,
        llm_type=body.llm_type,
        is_activated=body.is_activated,
        is_default=body.is_default,
        config=body.config,
    )


@router.get("/providers/{provider_id}/models", response_model=list[str])
async def list_provider_models(
    provider_id: uuid.UUID,
    type: str = "completion",
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_llm_provider_models(db, provider_id, type=type)


@router.delete("/providers/{provider_id}", status_code=204)
async def delete_provider(
    provider_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_llm_provider(db, provider_id)
