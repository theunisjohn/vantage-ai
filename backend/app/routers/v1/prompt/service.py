import uuid

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ....orm.models.llm import PromptStore
from ....orm.models.workspace import Workspace, WorkspacePromptStore
from ....orm.pydantic.prompt import PromptResponse

# Roles a workspace→prompt link can carry (WorkspacePromptStore.prompt_type).
VALID_PROMPT_TYPES = {"system", "preamble", "classifier"}


async def _get_prompt_or_404(db: AsyncSession, prompt_id: uuid.UUID) -> PromptStore:
    row = (
        await db.execute(select(PromptStore).where(PromptStore.id == prompt_id))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Prompt not found")
    return row


async def _validate_workspace_ids(
    db: AsyncSession, workspace_ids: list[uuid.UUID],
) -> None:
    if not workspace_ids:
        return
    unique_ids = list({wid for wid in workspace_ids})
    result = await db.execute(
        select(Workspace.id).where(Workspace.id.in_(unique_ids))
    )
    found = {row for row in result.scalars().all()}
    missing = [str(wid) for wid in unique_ids if wid not in found]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown workspace IDs: {missing}",
        )


async def _load_workspace_ids(
    db: AsyncSession, prompt_id: uuid.UUID,
) -> list[uuid.UUID]:
    rows = (
        await db.execute(
            select(WorkspacePromptStore.workspace_id).where(
                WorkspacePromptStore.prompt_store_id == prompt_id
            )
        )
    ).scalars().all()
    return list(rows)


async def _sync_workspace_links(
    db: AsyncSession, prompt_id: uuid.UUID, workspace_ids: list[uuid.UUID],
) -> None:
    """Replace this prompt's workspace links, keeping each surviving link's
    role.

    ``prompt_type`` lives on the link, not the prompt, and this delete/insert
    spans *every* workspace the prompt is used by. Re-inserting without the
    existing role let the ``server_default`` reset it to "system", so linking a
    prompt to one workspace silently demoted its classifier/preamble role in
    all the others.
    """
    # Columns, not entities: loading ORM instances here would leave them in the
    # identity map, and the bulk delete below doesn't evict them — the
    # re-inserted rows would then collide with them on flush.
    existing = {
        wid: ptype
        for wid, ptype in (
            await db.execute(
                select(
                    WorkspacePromptStore.workspace_id,
                    WorkspacePromptStore.prompt_type,
                ).where(WorkspacePromptStore.prompt_store_id == prompt_id)
            )
        ).all()
    }
    await db.execute(
        delete(WorkspacePromptStore).where(
            WorkspacePromptStore.prompt_store_id == prompt_id
        )
    )
    seen: set[uuid.UUID] = set()
    for wid in workspace_ids:
        if wid in seen:
            continue
        seen.add(wid)
        db.add(WorkspacePromptStore(
            workspace_id=wid,
            prompt_store_id=prompt_id,
            prompt_type=existing.get(wid, "system"),
        ))


def _build_response(prompt: PromptStore, workspaces: list[uuid.UUID]) -> PromptResponse:
    return PromptResponse(
        id=prompt.id,
        domain=prompt.domain,
        title=prompt.title,
        prompt_text=prompt.prompt_text,
        workspaces=workspaces,
    )


async def create_prompt(
    db: AsyncSession,
    *,
    domain: str,
    title: str,
    prompt_text: str,
    workspaces: list[uuid.UUID],
) -> PromptResponse:
    await _validate_workspace_ids(db, workspaces)

    row = PromptStore(domain=domain, title=title, prompt_text=prompt_text)
    db.add(row)
    await db.flush()

    if workspaces:
        await _sync_workspace_links(db, row.id, workspaces)

    await db.commit()
    await db.refresh(row)
    linked = await _load_workspace_ids(db, row.id)
    return _build_response(row, linked)


async def list_prompts(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID | None = None,
    domain: str | None = None,
    search: str | None = None,
) -> list[PromptResponse]:
    stmt = select(PromptStore)
    if workspace_id is not None:
        stmt = stmt.join(
            WorkspacePromptStore,
            WorkspacePromptStore.prompt_store_id == PromptStore.id,
        ).where(WorkspacePromptStore.workspace_id == workspace_id)
    if domain is not None:
        stmt = stmt.where(PromptStore.domain == domain)
    if search:
        like = f"%{search.lower()}%"
        stmt = stmt.where(
            (PromptStore.title.ilike(like)) | (PromptStore.prompt_text.ilike(like))
        )
    stmt = stmt.order_by(PromptStore.domain, PromptStore.title)

    prompts = (await db.execute(stmt)).scalars().all()
    if not prompts:
        return []

    prompt_ids = [p.id for p in prompts]
    link_rows = (
        await db.execute(
            select(
                WorkspacePromptStore.prompt_store_id,
                WorkspacePromptStore.workspace_id,
            ).where(WorkspacePromptStore.prompt_store_id.in_(prompt_ids))
        )
    ).all()

    link_map: dict[uuid.UUID, list[uuid.UUID]] = {pid: [] for pid in prompt_ids}
    for pid, wid in link_rows:
        link_map[pid].append(wid)

    return [_build_response(p, link_map.get(p.id, [])) for p in prompts]


async def list_prompt_domains(db: AsyncSession) -> list[str]:
    rows = (
        await db.execute(
            select(PromptStore.domain).distinct().order_by(PromptStore.domain)
        )
    ).scalars().all()
    return list(rows)


async def get_prompt(db: AsyncSession, prompt_id: uuid.UUID) -> PromptResponse:
    row = await _get_prompt_or_404(db, prompt_id)
    linked = await _load_workspace_ids(db, row.id)
    return _build_response(row, linked)


async def update_prompt(
    db: AsyncSession,
    prompt_id: uuid.UUID,
    *,
    domain: str | None,
    title: str | None,
    prompt_text: str | None,
    workspaces: list[uuid.UUID] | None,
) -> PromptResponse:
    row = await _get_prompt_or_404(db, prompt_id)

    if domain is not None:
        row.domain = domain
    if title is not None:
        row.title = title
    if prompt_text is not None:
        row.prompt_text = prompt_text

    if workspaces is not None:
        await _validate_workspace_ids(db, workspaces)
        await _sync_workspace_links(db, row.id, workspaces)

    await db.commit()
    await db.refresh(row)
    linked = await _load_workspace_ids(db, row.id)
    return _build_response(row, linked)


async def link_prompt_to_workspace(
    db: AsyncSession, prompt_id: uuid.UUID, workspace_id: uuid.UUID,
    *,
    prompt_type: str | None = None,
) -> PromptResponse:
    """Idempotently add a workspace→prompt link for an existing prompt without
    disturbing its other links. Used by the builder's 'Use Prompt' action now
    that the library and prompt store are one table — picking a prompt links it
    rather than cloning it.

    ``prompt_type`` sets the role for *this* workspace only; omitted, an
    existing link keeps the role it already has."""
    row = await _get_prompt_or_404(db, prompt_id)
    await _validate_workspace_ids(db, [workspace_id])
    if prompt_type is not None and prompt_type not in VALID_PROMPT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"prompt_type must be one of {sorted(VALID_PROMPT_TYPES)}",
        )
    link = (
        await db.execute(
            select(WorkspacePromptStore).where(
                WorkspacePromptStore.prompt_store_id == prompt_id,
                WorkspacePromptStore.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if link is None:
        db.add(WorkspacePromptStore(
            workspace_id=workspace_id,
            prompt_store_id=prompt_id,
            prompt_type=prompt_type or "system",
        ))
        await db.commit()
    elif prompt_type is not None and link.prompt_type != prompt_type:
        link.prompt_type = prompt_type
        await db.commit()
    linked = await _load_workspace_ids(db, row.id)
    return _build_response(row, linked)


async def delete_prompt(db: AsyncSession, prompt_id: uuid.UUID) -> None:
    row = await _get_prompt_or_404(db, prompt_id)
    await db.execute(
        delete(WorkspacePromptStore).where(
            WorkspacePromptStore.prompt_store_id == prompt_id
        )
    )
    await db.delete(row)
    await db.commit()
