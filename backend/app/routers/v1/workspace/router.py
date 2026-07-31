import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import get_current_user, require_minimum_role
from ....core.database import get_app_db
from ....orm.pydantic.workspace import (
    CreateSkillRequest,
    CreateWorkspaceRequest,
    DiscoverMcpToolsRequest,
    DiscoverMcpToolsResponse,
    DiscoveredMcpTool,
    PublishWorkspaceRequest,
    SeedDefaultCanvasRequest,
    SkillRegistryEntry,
    SkillResponse,
    UpdateSkillRequest,
    UpdateWorkspaceRequest,
    WorkspaceResponse,
)
from .service import (
    create_skill,
    create_workspace,
    delete_skill,
    delete_workspace,
    discover_mcp_tools_or_400,
    get_skill,
    get_workspace,
    list_skill_registry,
    list_skills,
    list_workspaces,
    list_workspaces_for_user,
    seed_default_workspace_canvas,
    set_workspace_published,
    update_skill,
    update_workspace,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


# ---------------------------------------------------------------------------
# Skills (placed before /{workspace_id} routes so static paths win)
# ---------------------------------------------------------------------------

@router.get("/skills/registry", response_model=list[SkillRegistryEntry])
async def list_skills_registry(
    current_user: dict = Depends(require_minimum_role(2)),
):
    """Every supported skill definition from skill_registry.json."""
    return list_skill_registry()


@router.post(
    "/skills/discover-mcp",
    response_model=DiscoverMcpToolsResponse,
)
async def discover_mcp_tools_endpoint(
    body: DiscoverMcpToolsRequest,
    current_user: dict = Depends(require_minimum_role(2)),
):
    """Live MCP discovery — opens a transient session with the supplied
    config and returns the advertised tool list. Does not touch the DB.
    The SkillForm calls this from the 'Discover' button so the user can
    review tools before saving.
    """
    discovered = await discover_mcp_tools_or_400(body.config)
    return DiscoverMcpToolsResponse(
        tools=[DiscoveredMcpTool(**t) for t in discovered],
    )


@router.post("/skills", response_model=SkillResponse, status_code=201)
async def create_skill_endpoint(
    body: CreateSkillRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_skill(
        db,
        name=body.name,
        identifier=body.identifier,
        description=body.description,
        config=body.config,
        is_fixed=body.is_fixed,
    )


@router.get("/skills", response_model=list[SkillResponse])
async def list_skills_endpoint(
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_skills(db)


@router.get("/skills/{skill_id}", response_model=SkillResponse)
async def get_skill_endpoint(
    skill_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_skill(db, skill_id)


@router.patch("/skills/{skill_id}", response_model=SkillResponse)
async def update_skill_endpoint(
    skill_id: uuid.UUID,
    body: UpdateSkillRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_skill(
        db,
        skill_id,
        name=body.name,
        identifier=body.identifier,
        description=body.description,
        config=body.config,
        is_fixed=body.is_fixed,
    )


@router.delete("/skills/{skill_id}", status_code=204)
async def delete_skill_endpoint(
    skill_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_skill(db, skill_id)


@router.post("/seed-default-canvas", response_model=WorkspaceResponse | None)
async def seed_default_canvas(
    body: SeedDefaultCanvasRequest | None = None,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    """Last step of the setup wizard: place the freshly created completion
    provider and the seeded default system prompt on the default workspace's
    canvas. Idempotent — a canvas that already has components is left alone,
    and ``null`` comes back when there is nothing to seed."""
    return await seed_default_workspace_canvas(
        db, llm_provider_id=body.llm_provider_id if body else None,
    )


@router.post("", response_model=WorkspaceResponse, status_code=201)
async def create(
    body: CreateWorkspaceRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await create_workspace(
        db,
        name=body.name,
        slug=body.slug,
        description=body.description,
        config=body.config,
        config_layout=body.config_layout,
        llm_providers=body.llm_providers,
        skills=body.skills,
        data_sources=body.data_sources,
        prompt_stores=body.prompt_stores,
        groups=body.groups,
    )


@router.get("", response_model=list[WorkspaceResponse])
async def list_all(
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_workspaces(db)


@router.get("/mine", response_model=list[WorkspaceResponse])
async def list_mine(
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_app_db),
):
    """Workspaces visible to the calling user via their group memberships.
    Powers the consumer dashboard's workspace picker — admins still hit
    ``GET /workspaces`` for the unfiltered list.

    Auth: any authenticated user. The clearance-level gate used by the
    admin endpoints isn't appropriate here — access is granted by the
    User → Group → Workspace join, not by role tier. Users who belong to
    no groups simply get an empty list."""
    return await list_workspaces_for_user(
        db, user_id=uuid.UUID(current_user["sub"]),
    )


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_one(
    workspace_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_workspace(db, workspace_id)


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def update(
    workspace_id: uuid.UUID,
    body: UpdateWorkspaceRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_workspace(
        db,
        workspace_id,
        name=body.name,
        slug=body.slug,
        description=body.description,
        config=body.config,
        config_layout=body.config_layout,
        llm_providers=body.llm_providers,
        skills=body.skills,
        data_sources=body.data_sources,
        prompt_stores=body.prompt_stores,
        groups=body.groups,
    )


@router.post("/{workspace_id}/publish", response_model=WorkspaceResponse)
async def publish(
    workspace_id: uuid.UUID,
    body: PublishWorkspaceRequest,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    """Publish (visible to consumers) or unpublish a workspace. Builder-tier
    only (role >= ML Engineer)."""
    return await set_workspace_published(db, workspace_id, published=body.published)


@router.delete("/{workspace_id}", status_code=204)
async def remove(
    workspace_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(2)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_workspace(db, workspace_id)
