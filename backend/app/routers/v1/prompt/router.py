import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import require_minimum_role
from ....core.database import get_app_db
from ....orm.pydantic.prompt import (
    CreatePromptRequest,
    PromptResponse,
    UpdatePromptRequest,
)
from .service import (
    create_prompt,
    delete_prompt,
    get_prompt,
    link_prompt_to_workspace,
    list_prompt_domains,
    list_prompts,
    update_prompt,
)

router = APIRouter(prefix="/prompts", tags=["prompts"])


@router.post("", response_model=PromptResponse, status_code=201)
async def create(
    body: CreatePromptRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_prompt(
        db,
        domain=body.domain,
        title=body.title,
        prompt_text=body.prompt_text,
        workspaces=body.workspaces,
    )


@router.get("", response_model=list[PromptResponse])
async def list_all(
    workspace_id: uuid.UUID | None = Query(default=None),
    domain: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_prompts(
        db, workspace_id=workspace_id, domain=domain, search=search
    )


# Declared before /{prompt_id} so the literal path wins over the UUID param.
@router.get("/domains", response_model=list[str])
async def list_domains(
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_prompt_domains(db)


@router.get("/{prompt_id}", response_model=PromptResponse)
async def get(
    prompt_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_prompt(db, prompt_id)


@router.patch("/{prompt_id}", response_model=PromptResponse)
async def update(
    prompt_id: uuid.UUID,
    body: UpdatePromptRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_prompt(
        db,
        prompt_id,
        domain=body.domain,
        title=body.title,
        prompt_text=body.prompt_text,
        workspaces=body.workspaces,
    )


@router.post("/{prompt_id}/workspaces/{workspace_id}", response_model=PromptResponse)
async def link_workspace(
    prompt_id: uuid.UUID,
    workspace_id: uuid.UUID,
    prompt_type: str | None = None,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await link_prompt_to_workspace(
        db, prompt_id, workspace_id, prompt_type=prompt_type,
    )


@router.delete("/{prompt_id}", status_code=204)
async def delete(
    prompt_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_prompt(db, prompt_id)
