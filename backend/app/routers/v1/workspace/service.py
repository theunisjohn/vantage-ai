import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ....agent.skills.mcp_client import discover_mcp_tools
from ....core.logger import get_logger
from ....core.skills import (
    get_skill_spec,
    load_skill_registry,
    validate_skill_config,
)
from ....orm.repository import database as repo
from ....orm.models.auth import User, UserGroup
from ....orm.models.conversation import Thread, ThreadMessage, ThreadStats
from ....orm.models.llm import LlmProvider, PromptStore
from ....orm.models.workspace import (
    GroupWorkspace,
    Skill,
    Workspace,
    WorkspaceConfig,
    WorkspaceDataSource,
    WorkspaceLlmProvider,
    WorkspacePromptStore,
    WorkspaceSkill,
)
from ....orm.pydantic.workspace import (
    SkillRegistryEntry,
    WorkspaceDataSourceItem,
    WorkspaceDataSourceResponse,
    WorkspaceGroupItem,
    WorkspaceLlmProviderItem,
    WorkspaceLlmProviderResponse,
    WorkspacePromptStoreItem,
    WorkspacePromptStoreResponse,
    WorkspaceResponse,
    WorkspaceSkillItem,
    WorkspaceSkillResponse,
)

logger = get_logger("WORKSPACE/SERVICE")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_workspace_or_404(db: AsyncSession, workspace_id: uuid.UUID) -> Workspace:
    result = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return row


async def _build_response(db: AsyncSession, workspace: Workspace) -> WorkspaceResponse:
    wid = workspace.id

    llm_rows = (await db.execute(
        select(WorkspaceLlmProvider).where(WorkspaceLlmProvider.workspace_id == wid)
    )).scalars().all()

    skill_rows = (await db.execute(
        select(WorkspaceSkill).where(WorkspaceSkill.workspace_id == wid)
    )).scalars().all()

    ds_rows = (await db.execute(
        select(WorkspaceDataSource).where(WorkspaceDataSource.workspace_id == wid)
    )).scalars().all()

    ps_rows = (await db.execute(
        select(WorkspacePromptStore).where(WorkspacePromptStore.workspace_id == wid)
    )).scalars().all()

    group_rows = (await db.execute(
        select(GroupWorkspace).where(GroupWorkspace.workspace_id == wid)
    )).scalars().all()

    # `config` is the latest snapshot from app.workspace_config (versioned).
    config = await repo.get_latest_workspace_config_dict(db, wid)

    return WorkspaceResponse(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        description=workspace.description,
        config=config or None,
        config_layout=workspace.config_layout,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
        published_at=workspace.published_at,
        llm_providers=[WorkspaceLlmProviderResponse.model_validate(r) for r in llm_rows],
        skills=[WorkspaceSkillResponse.model_validate(r) for r in skill_rows],
        data_sources=[WorkspaceDataSourceResponse.model_validate(r) for r in ds_rows],
        prompt_stores=[WorkspacePromptStoreResponse.model_validate(r) for r in ps_rows],
        groups=[r.group_id for r in group_rows],
    )


# ---------------------------------------------------------------------------
# Link sync helpers (replace-all strategy)
# ---------------------------------------------------------------------------

async def _sync_llm_providers(
    db: AsyncSession, workspace_id: uuid.UUID, items: list[WorkspaceLlmProviderItem],
) -> None:
    await db.execute(
        delete(WorkspaceLlmProvider).where(WorkspaceLlmProvider.workspace_id == workspace_id)
    )
    for item in items:
        db.add(WorkspaceLlmProvider(
            workspace_id=workspace_id,
            llm_provider_id=item.llm_provider_id,
            is_default=item.is_default,
        ))


async def _sync_skills(
    db: AsyncSession, workspace_id: uuid.UUID, items: list[WorkspaceSkillItem],
) -> None:
    await db.execute(
        delete(WorkspaceSkill).where(WorkspaceSkill.workspace_id == workspace_id)
    )
    seen: set[uuid.UUID] = set()
    for item in items:
        if item.skill_id in seen:
            continue
        skill = (
            await db.execute(select(Skill).where(Skill.id == item.skill_id))
        ).scalar_one_or_none()
        if skill is None:
            raise HTTPException(
                status_code=400,
                detail=f"Skill '{item.skill_id}' does not exist",
            )
        seen.add(item.skill_id)
        db.add(WorkspaceSkill(workspace_id=workspace_id, skill_id=item.skill_id))


async def _sync_data_sources(
    db: AsyncSession, workspace_id: uuid.UUID, items: list[WorkspaceDataSourceItem],
) -> None:
    await db.execute(
        delete(WorkspaceDataSource).where(WorkspaceDataSource.workspace_id == workspace_id)
    )
    for item in items:
        db.add(WorkspaceDataSource(workspace_id=workspace_id, data_source_id=item.data_source_id))


async def _sync_prompt_stores(
    db: AsyncSession, workspace_id: uuid.UUID, items: list[WorkspacePromptStoreItem],
) -> None:
    await db.execute(
        delete(WorkspacePromptStore).where(WorkspacePromptStore.workspace_id == workspace_id)
    )
    # The link PK is (workspace_id, prompt_store_id) so a prompt links once per
    # workspace; dedupe on prompt id (last item's type wins).
    by_prompt: dict[uuid.UUID, str] = {}
    for item in items:
        by_prompt[item.prompt_store_id] = item.prompt_type or "system"
    for prompt_store_id, prompt_type in by_prompt.items():
        db.add(WorkspacePromptStore(
            workspace_id=workspace_id,
            prompt_store_id=prompt_store_id,
            prompt_type=prompt_type,
        ))


async def _sync_groups(
    db: AsyncSession, workspace_id: uuid.UUID, items: list[WorkspaceGroupItem],
) -> None:
    await db.execute(
        delete(GroupWorkspace).where(GroupWorkspace.workspace_id == workspace_id)
    )
    for item in items:
        db.add(GroupWorkspace(workspace_id=workspace_id, group_id=item.group_id))


# ---------------------------------------------------------------------------
# Service functions
# ---------------------------------------------------------------------------

async def create_workspace(
    db: AsyncSession,
    *,
    name: str,
    slug: str,
    description: str | None,
    config: dict[str, Any] | None,
    config_layout: dict[str, Any] | None,
    llm_providers: list[WorkspaceLlmProviderItem] | None,
    skills: list[WorkspaceSkillItem] | None,
    data_sources: list[WorkspaceDataSourceItem] | None,
    prompt_stores: list[WorkspacePromptStoreItem] | None,
    groups: list[WorkspaceGroupItem] | None,
) -> WorkspaceResponse:
    row = Workspace(
        name=name,
        slug=slug,
        description=description,
        config_layout=config_layout,
    )
    db.add(row)
    await db.flush()

    # Always write at least one initial config row so `latest` lookups never
    # hit "no rows found" surprise paths. Seed the history hard-cap default
    # (see app/agent/memory.py) when the caller didn't set it, so new agents
    # trim to the last 20 messages instead of growing unbounded.
    initial_config = dict(config or {})
    initial_config.setdefault("agent_max_history_messages", 20)
    await repo.write_workspace_config(db, row.id, initial_config)

    if llm_providers:
        await _sync_llm_providers(db, row.id, llm_providers)
    if skills:
        await _sync_skills(db, row.id, skills)
    if data_sources:
        await _sync_data_sources(db, row.id, data_sources)
    if prompt_stores:
        await _sync_prompt_stores(db, row.id, prompt_stores)
    if groups:
        await _sync_groups(db, row.id, groups)

    await db.commit()
    await db.refresh(row)
    return await _build_response(db, row)


async def list_workspaces(db: AsyncSession) -> list[WorkspaceResponse]:
    result = await db.execute(select(Workspace))
    workspaces = result.scalars().all()
    return [await _build_response(db, w) for w in workspaces]


async def list_workspaces_for_user(
    db: AsyncSession, *, user_id: uuid.UUID,
) -> list[WorkspaceResponse]:
    """Workspaces the given user can see, joining
    ``User → UserGroup → GroupWorkspace → Workspace``. ``is_root`` users
    bypass the join and get every workspace.

    Used by the consumer dashboard to surface only the workspaces tied to
    the caller's groups (not the full admin list).
    """
    user_row = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user_row is None:
        return []
    if user_row.is_root:
        result = await db.execute(select(Workspace).order_by(Workspace.name.asc()))
        return [await _build_response(db, w) for w in result.scalars().all()]

    # NOTE: ``.distinct()`` on the full row would force Postgres to compare
    # ``config_layout`` (JSON) for equality, which has no operator. The join
    # can return the same workspace once per matching group; dedupe on id in
    # Python after the fetch instead. The row count is small (workspaces a
    # user belongs to) so the cost is negligible.
    stmt = (
        select(Workspace)
        .join(GroupWorkspace, GroupWorkspace.workspace_id == Workspace.id)
        .join(UserGroup, UserGroup.group_id == GroupWorkspace.group_id)
        .where(
            UserGroup.user_id == user_id,
            # Consumers only see PUBLISHED workspaces, even with access rights.
            Workspace.published_at.is_not(None),
        )
        .order_by(Workspace.name.asc())
    )
    result = await db.execute(stmt)
    seen: set[uuid.UUID] = set()
    workspaces: list[Workspace] = []
    for row in result.scalars().all():
        if row.id in seen:
            continue
        seen.add(row.id)
        workspaces.append(row)
    return [await _build_response(db, w) for w in workspaces]


async def get_workspace(db: AsyncSession, workspace_id: uuid.UUID) -> WorkspaceResponse:
    row = await _get_workspace_or_404(db, workspace_id)
    return await _build_response(db, row)


async def update_workspace(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    name: str | None,
    slug: str | None,
    description: str | None,
    config: dict[str, Any] | None,
    config_layout: dict[str, Any] | None,
    llm_providers: list[WorkspaceLlmProviderItem] | None,
    skills: list[WorkspaceSkillItem] | None,
    data_sources: list[WorkspaceDataSourceItem] | None,
    prompt_stores: list[WorkspacePromptStoreItem] | None,
    groups: list[WorkspaceGroupItem] | None,
) -> WorkspaceResponse:
    row = await _get_workspace_or_404(db, workspace_id)

    if name is not None:
        row.name = name
    if slug is not None:
        row.slug = slug
    if description is not None:
        row.description = description
    if config is not None:
        # Append a new version of the workspace config; previous active row
        # is flipped to inactive.
        await repo.write_workspace_config(db, workspace_id, config)
    if config_layout is not None:
        row.config_layout = config_layout

    if llm_providers is not None:
        await _sync_llm_providers(db, workspace_id, llm_providers)
    if skills is not None:
        await _sync_skills(db, workspace_id, skills)
    if data_sources is not None:
        await _sync_data_sources(db, workspace_id, data_sources)
    if prompt_stores is not None:
        await _sync_prompt_stores(db, workspace_id, prompt_stores)
    if groups is not None:
        await _sync_groups(db, workspace_id, groups)

    await db.commit()
    await db.refresh(row)
    repo.invalidate_workspace(workspace_id)
    return await _build_response(db, row)


async def set_workspace_published(
    db: AsyncSession, workspace_id: uuid.UUID, *, published: bool,
) -> WorkspaceResponse:
    """Publish or unpublish a workspace. Publishing stamps ``published_at``
    with the current time; unpublishing clears it. An unpublished workspace
    is hidden from consumers regardless of their access rights."""
    row = await _get_workspace_or_404(db, workspace_id)
    row.published_at = datetime.now(timezone.utc) if published else None
    await db.commit()
    await db.refresh(row)
    repo.invalidate_workspace(workspace_id)
    return await _build_response(db, row)


# ---------------------------------------------------------------------------
# First-run canvas seeding
# ---------------------------------------------------------------------------

# The workspace shipped by db/app_schema_tables.sql. Looked up by slug (not by
# id) so a re-seeded or renamed install still resolves.
DEFAULT_WORKSPACE_SLUG = "default-workspace"

# app.prompt_store row 'Custom / Default' — the generic assistant system prompt
# seeded with the schema. Dropped onto the first-run canvas so the default
# workspace answers sensibly before the admin writes their own prompt.
DEFAULT_PROMPT_STORE_ID = uuid.UUID("11865b16-dfea-4d1e-a94e-5e43a3183bc5")

# Canvas geometry — mirrors the builder's own stacking (x=40, 96px steps) so a
# seeded canvas is indistinguishable from one the user laid out.
_SEED_NODE_X = 40
_SEED_NODE_Y = 40
_SEED_NODE_STEP_Y = 96


def _seed_node_id() -> str:
    return f"n_{uuid.uuid4()}"


def _seed_edge_id() -> str:
    return f"e_{uuid.uuid4()}"


async def _resolve_seed_provider(
    db: AsyncSession, llm_provider_id: uuid.UUID | None,
) -> LlmProvider | None:
    """The completion provider to drop on the first-run canvas: the one the
    caller just created, else the default completion provider, else the only
    completion provider on the system. Returns None when there's nothing to
    place."""
    if llm_provider_id is not None:
        row = (await db.execute(
            select(LlmProvider).where(LlmProvider.id == llm_provider_id)
        )).scalar_one_or_none()
        if row is None:
            raise HTTPException(
                status_code=400,
                detail=f"LLM provider '{llm_provider_id}' does not exist",
            )
        if row.llm_type != "completion":
            raise HTTPException(
                status_code=400,
                detail="Only completion providers can be placed on the canvas",
            )
        return row

    completion = (await db.execute(
        select(LlmProvider).where(LlmProvider.llm_type == "completion")
    )).scalars().all()
    if not completion:
        return None
    for row in completion:
        if row.is_default:
            return row
    return completion[0] if len(completion) == 1 else None


async def seed_default_workspace_canvas(
    db: AsyncSession, *, llm_provider_id: uuid.UUID | None = None,
) -> WorkspaceResponse | None:
    """Wire the first-run agent for the seeded default workspace.

    Called at the end of the setup wizard, once the root admin exists and the
    first completion provider has been saved: places that provider (as the
    agent's default LLM) plus the seeded 'Custom / Default' system prompt on
    the default workspace's canvas, and creates the matching link rows so the
    agent runtime picks them up.

    Idempotent and non-destructive — a canvas that already has nodes, or a
    workspace that already has provider/prompt links, is returned untouched so
    re-running setup never clobbers an admin's wiring. Returns ``None`` when
    there is no default workspace or no completion provider to place.
    """
    workspace = (await db.execute(
        select(Workspace).where(Workspace.slug == DEFAULT_WORKSPACE_SLUG)
    )).scalars().first()
    if workspace is None:
        logger.log(
            f"no '{DEFAULT_WORKSPACE_SLUG}' workspace — skipping first-run canvas seed"
        )
        return None

    layout = workspace.config_layout if isinstance(workspace.config_layout, dict) else {}
    existing_nodes = layout.get("nodes")
    if existing_nodes:
        return await _build_response(db, workspace)

    existing_links = (await db.execute(
        select(WorkspaceLlmProvider.id).where(
            WorkspaceLlmProvider.workspace_id == workspace.id
        ).limit(1)
    )).first()
    existing_prompts = (await db.execute(
        select(WorkspacePromptStore.prompt_store_id).where(
            WorkspacePromptStore.workspace_id == workspace.id
        ).limit(1)
    )).first()
    if existing_links or existing_prompts:
        return await _build_response(db, workspace)

    provider = await _resolve_seed_provider(db, llm_provider_id)
    if provider is None:
        logger.log("no completion provider to seed — skipping first-run canvas seed")
        return None
    # Read the columns we still need after the commit up front — the ORM row
    # may be expired by then, and re-loading it lazily is not safe on an async
    # session.
    provider_id, provider_name = provider.id, provider.name
    workspace_id = workspace.id

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    y = _SEED_NODE_Y

    provider_node_id = _seed_node_id()
    nodes.append({
        "id": provider_node_id,
        "type": "ai_provider",
        "ref_id": str(provider_id),
        "is_default": True,
        "x": _SEED_NODE_X,
        "y": y,
    })
    edges.append({
        "id": _seed_edge_id(),
        "source": provider_node_id,
        "target": "agent",
        "target_slot": "ai_provider",
    })
    y += _SEED_NODE_STEP_Y

    # The default prompt is only placed when its row survived (an admin may
    # have deleted it); a missing prompt leaves the provider seed intact.
    prompt_id = (await db.execute(
        select(PromptStore.id).where(PromptStore.id == DEFAULT_PROMPT_STORE_ID)
    )).scalar_one_or_none()
    prompt_stores: list[WorkspacePromptStoreItem] = []
    if prompt_id is not None:
        prompt_node_id = _seed_node_id()
        nodes.append({
            "id": prompt_node_id,
            "type": "prompt",
            "ref_id": str(prompt_id),
            "prompt_type": "system",
            "x": _SEED_NODE_X,
            "y": y,
        })
        edges.append({
            "id": _seed_edge_id(),
            "source": prompt_node_id,
            "target": "agent",
            "target_slot": "prompt",
        })
        prompt_stores.append(
            WorkspacePromptStoreItem(prompt_store_id=prompt_id, prompt_type="system")
        )
    else:
        logger.log(
            f"default prompt {DEFAULT_PROMPT_STORE_ID} not found — "
            "seeding the canvas with the provider only"
        )

    await _sync_llm_providers(
        db,
        workspace_id,
        [WorkspaceLlmProviderItem(llm_provider_id=provider_id, is_default=True)],
    )
    if prompt_stores:
        await _sync_prompt_stores(db, workspace_id, prompt_stores)

    # Preserve any agent-block position a previous layout carried.
    workspace.config_layout = {**layout, "nodes": nodes, "edges": edges}

    await db.commit()
    await db.refresh(workspace)
    repo.invalidate_workspace(workspace_id)
    logger.log(
        f"seeded default workspace canvas with provider '{provider_name}'"
        + (" and the default system prompt" if prompt_stores else "")
    )
    return await _build_response(db, workspace)


# ---------------------------------------------------------------------------
# Skill registry + CRUD
# ---------------------------------------------------------------------------

def list_skill_registry() -> list[SkillRegistryEntry]:
    """Return every skill definition from the registry JSON."""
    return [SkillRegistryEntry(**spec) for spec in load_skill_registry().values()]


def _get_skill_spec_or_400(identifier: str) -> dict[str, Any]:
    try:
        return get_skill_spec(identifier)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _validate_skill_config_or_400(
    identifier: str,
    config: dict[str, Any],
    *,
    partial: bool = False,
) -> dict[str, Any]:
    try:
        return validate_skill_config(identifier, config, partial=partial)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


async def discover_mcp_tools_or_400(
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    """Open a live MCP session against the supplied config and return the
    discovered tool schemas. Exposed as a standalone helper so the
    ``POST /workspaces/skills/discover-mcp`` endpoint can invoke discovery
    *without* writing to the database. The save path no longer auto-
    discovers — see the routers for the explicit flow.
    """
    try:
        discovered = await discover_mcp_tools(config)
    except ImportError as exc:
        raise HTTPException(
            status_code=500,
            detail=(
                "MCP SDK is not installed. Add the `mcp` package to the "
                f"backend environment and restart. ({exc})"
            ),
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"MCP server unreachable or rejected the handshake: {exc}",
        )
    if not discovered:
        raise HTTPException(
            status_code=400,
            detail=(
                "MCP server connected but advertised zero tools. Check the "
                "server_url / transport / auth fields."
            ),
        )
    return discovered


async def _get_skill_or_404(db: AsyncSession, skill_id: uuid.UUID) -> Skill:
    row = (await db.execute(select(Skill).where(Skill.id == skill_id))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    return row


async def create_skill(
    db: AsyncSession,
    *,
    name: str,
    identifier: str,
    description: str | None,
    config: dict[str, Any],
    is_fixed: bool,
) -> Skill:
    _get_skill_spec_or_400(identifier)
    normalized = _validate_skill_config_or_400(identifier, config, partial=False)

    row = Skill(
        name=name,
        identifier=identifier,
        description=description,
        config=normalized,
        is_fixed=is_fixed,
    )
    db.add(row)
    await db.flush()
    await db.commit()
    await db.refresh(row)
    return row


async def list_skills(db: AsyncSession) -> list[Skill]:
    rows = (await db.execute(select(Skill).order_by(Skill.name.asc()))).scalars().all()
    return list(rows)


async def get_skill(db: AsyncSession, skill_id: uuid.UUID) -> Skill:
    return await _get_skill_or_404(db, skill_id)


async def update_skill(
    db: AsyncSession,
    skill_id: uuid.UUID,
    *,
    name: str | None,
    identifier: str | None,
    description: str | None,
    config: dict[str, Any] | None,
    is_fixed: bool | None,
) -> Skill:
    row = await _get_skill_or_404(db, skill_id)

    effective_identifier = identifier if identifier is not None else row.identifier
    identifier_changed = identifier is not None and identifier != row.identifier

    _get_skill_spec_or_400(effective_identifier)

    if identifier_changed and config is None:
        raise HTTPException(
            status_code=400,
            detail="Changing skill identifier requires a full replacement config",
        )

    if config is not None:
        if identifier_changed:
            normalized = _validate_skill_config_or_400(
                effective_identifier, config, partial=False,
            )
        else:
            # Merge incoming config over what's stored. The caller is
            # responsible for sending an explicit ``_discovered_tools``
            # cache when they want to refresh it (typically right after the
            # discover-mcp endpoint succeeds); otherwise the existing cache
            # survives an unrelated edit (e.g. a user just trimming
            # tool_allowlist).
            merged = dict(row.config or {})
            merged.update(config)
            normalized = _validate_skill_config_or_400(
                effective_identifier, merged, partial=False,
            )
        row.config = normalized

    if name is not None:
        row.name = name
    if identifier is not None:
        row.identifier = identifier
    if description is not None:
        row.description = description
    if is_fixed is not None:
        row.is_fixed = is_fixed

    await db.commit()
    await db.refresh(row)
    return row


async def delete_skill(db: AsyncSession, skill_id: uuid.UUID) -> None:
    row = await _get_skill_or_404(db, skill_id)
    linked = (
        await db.execute(
            select(WorkspaceSkill.id).where(WorkspaceSkill.skill_id == skill_id).limit(1)
        )
    ).scalar_one_or_none()
    if linked is not None:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete skill while a workspace still references it",
        )
    await db.delete(row)
    await db.commit()


async def delete_workspace(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    row = await _get_workspace_or_404(db, workspace_id)

    await db.execute(
        delete(WorkspaceLlmProvider).where(WorkspaceLlmProvider.workspace_id == workspace_id)
    )
    await db.execute(
        delete(WorkspaceSkill).where(WorkspaceSkill.workspace_id == workspace_id)
    )
    await db.execute(
        delete(WorkspaceDataSource).where(WorkspaceDataSource.workspace_id == workspace_id)
    )
    await db.execute(
        delete(WorkspacePromptStore).where(WorkspacePromptStore.workspace_id == workspace_id)
    )
    await db.execute(
        delete(GroupWorkspace).where(GroupWorkspace.workspace_id == workspace_id)
    )
    # WorkspaceConfig has no FK to Workspace, so the cascade has to be
    # manual — otherwise versioned config rows (active + all historical
    # versions) orphan in app.workspace_config when the parent workspace is
    # deleted.
    await db.execute(
        delete(WorkspaceConfig).where(WorkspaceConfig.workspace_id == workspace_id)
    )

    # Threads (and their messages + stats) are also workspace-scoped but
    # carry no FK. Delete the dependent rows first via a subquery on
    # ``thread.id``, then the threads themselves. ThreadStats and
    # ThreadMessage reference ``thread_id``, not ``workspace_id``, so the
    # subquery is the simplest one-shot cascade.
    thread_ids_subq = select(Thread.id).where(Thread.workspace_id == workspace_id)
    await db.execute(
        delete(ThreadStats).where(ThreadStats.thread_id.in_(thread_ids_subq))
    )
    await db.execute(
        delete(ThreadMessage).where(ThreadMessage.thread_id.in_(thread_ids_subq))
    )
    await db.execute(
        delete(Thread).where(Thread.workspace_id == workspace_id)
    )

    await db.delete(row)
    await db.commit()
    repo.invalidate_workspace(workspace_id)
