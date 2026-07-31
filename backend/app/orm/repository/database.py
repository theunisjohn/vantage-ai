import uuid
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.auth import (
    Group,
    RefreshToken,
    Role,
    RoleGroup,
    User,
    UserGroup,
)
from ..models.conversation import Thread, ThreadMessage, ThreadStats
from ..models.data import DataConnector, DataSource
from ..models.documents import AppLog, Chunk, Document, DocumentCollection
from ..models.ingestion import Ingestion, IngestionConfig
from ..models.llm import EmbeddingProvider, LlmProvider, PromptStore
from ..models.system import SystemEvent
from ..models.workspace import (
    GroupWorkspace,
    Skill,
    Workspace,
    WorkspaceConfig,
    WorkspaceDataSource,
    WorkspaceLlmProvider,
    WorkspacePromptStore,
    WorkspaceSkill,
)
from ._cache import TTLCache


# ---------------------------------------------------------------------------
# Entity caches
# ---------------------------------------------------------------------------

_ENTITY_TTL_SECONDS = 30.0

_workspace_cache = TTLCache(_ENTITY_TTL_SECONDS)
_llm_provider_cache = TTLCache(_ENTITY_TTL_SECONDS)
_embedding_provider_cache = TTLCache(_ENTITY_TTL_SECONDS)
_data_connector_cache = TTLCache(_ENTITY_TTL_SECONDS)
_prompt_store_cache = TTLCache(_ENTITY_TTL_SECONDS)


def _cache_detached(db: AsyncSession, instance: object | None, cache: TTLCache, key) -> None:
    if instance is None:
        return
    db.expunge(instance)
    cache.set(key, instance)


def invalidate_workspace(workspace_id: uuid.UUID) -> None:
    _workspace_cache.invalidate(workspace_id)


def invalidate_llm_provider(provider_id: uuid.UUID) -> None:
    _llm_provider_cache.invalidate(provider_id)


def invalidate_embedding_provider(provider_id: uuid.UUID) -> None:
    _embedding_provider_cache.invalidate(provider_id)


def invalidate_data_connector(connector_id: uuid.UUID) -> None:
    _data_connector_cache.invalidate(connector_id)


def invalidate_prompt_store(prompt_store_id: uuid.UUID) -> None:
    _prompt_store_cache.invalidate(prompt_store_id)


def clear_entity_caches() -> None:
    _workspace_cache.clear()
    _llm_provider_cache.clear()
    _embedding_provider_cache.clear()
    _data_connector_cache.clear()
    _prompt_store_cache.clear()


# ---------------------------------------------------------------------------
# Document collection queries
# ---------------------------------------------------------------------------


async def list_document_collections(db: AsyncSession) -> list[DocumentCollection]:
    result = await db.execute(
        select(DocumentCollection).order_by(DocumentCollection.collection_name.asc())
    )
    return list(result.scalars().all())


async def get_document_collection_by_id(
    db: AsyncSession, collection_id: uuid.UUID,
) -> DocumentCollection | None:
    result = await db.execute(
        select(DocumentCollection).where(DocumentCollection.id == collection_id)
    )
    return result.scalar_one_or_none()


async def create_document_collection(
    db: AsyncSession, *, name: str,
) -> DocumentCollection:
    row = DocumentCollection(collection_name=name)
    db.add(row)
    await db.flush()
    return row


async def get_document_collection_by_name(
    db: AsyncSession, name: str,
) -> DocumentCollection | None:
    result = await db.execute(
        select(DocumentCollection).where(DocumentCollection.collection_name == name)
    )
    return result.scalar_one_or_none()


async def count_documents_in_collection(
    db: AsyncSession, collection_id: uuid.UUID,
) -> int:
    result = await db.execute(
        select(func.count()).select_from(Document).where(Document.collection == collection_id)
    )
    return int(result.scalar() or 0)


async def delete_document_collection(
    db: AsyncSession, collection_id: uuid.UUID,
) -> None:
    await db.execute(
        delete(DocumentCollection).where(DocumentCollection.id == collection_id)
    )


async def purge_collection(
    db: AsyncSession, collection_id: uuid.UUID,
) -> int:
    """Full teardown of a scratch collection (experiment ingestion variants):
    delete every Chunk of every Document in the collection, then the Documents,
    then the collection row. Returns the document count removed. Chunks are
    removed first because there's no FK cascade. Idempotent."""
    doc_ids = [
        row[0] for row in (await db.execute(
            select(Document.id).where(Document.collection == collection_id)
        )).all()
    ]
    if doc_ids:
        await db.execute(delete(Chunk).where(Chunk.document_id.in_(doc_ids)))
        await db.execute(delete(Document).where(Document.id.in_(doc_ids)))
    await db.execute(
        delete(DocumentCollection).where(DocumentCollection.id == collection_id)
    )
    await db.flush()
    return len(doc_ids)


# ---------------------------------------------------------------------------
# User queries
# ---------------------------------------------------------------------------

async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    # Email is the login identifier — matched case-insensitively.
    result = await db.execute(
        select(User).where(func.lower(User.email) == email.strip().lower())
    )
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: str) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def root_user_exists(db: AsyncSession) -> bool:
    result = await db.execute(
        select(User.id).where(User.is_root.is_(True)).limit(1)
    )
    return result.scalar_one_or_none() is not None


async def get_role_by_name(db: AsyncSession, name: str) -> Role | None:
    result = await db.execute(select(Role).where(Role.role_name == name))
    return result.scalar_one_or_none()


async def list_roles(db: AsyncSession) -> list[Role]:
    """All roles ordered by ascending clearance_level (lower = more access)."""
    result = await db.execute(
        select(Role).order_by(Role.clearance_level.asc(), Role.role_name.asc())
    )
    return list(result.scalars().all())


async def get_group_by_name(db: AsyncSession, name: str) -> Group | None:
    result = await db.execute(select(Group).where(Group.name == name))
    return result.scalar_one_or_none()


async def get_role_by_id(db: AsyncSession, role_id: uuid.UUID) -> Role | None:
    result = await db.execute(select(Role).where(Role.id == role_id))
    return result.scalar_one_or_none()


async def get_group_by_id(db: AsyncSession, group_id: uuid.UUID) -> Group | None:
    result = await db.execute(select(Group).where(Group.id == group_id))
    return result.scalar_one_or_none()


async def create_group(
    db: AsyncSession, *, name: str, description: str,
) -> Group:
    group = Group(name=name, description=description)
    db.add(group)
    await db.flush()
    return group


async def create_role_group(
    db: AsyncSession, *, role_id: uuid.UUID, group_id: uuid.UUID,
) -> RoleGroup:
    row = RoleGroup(role_id=role_id, group_id=group_id)
    db.add(row)
    await db.flush()
    return row


async def create_user(
    db: AsyncSession, *, email: str, full_name: str | None, hashed_password: str,
) -> User:
    user = User(email=email, full_name=full_name, hashed_password=hashed_password)
    db.add(user)
    await db.flush()
    return user


async def create_user_group(
    db: AsyncSession, *, user_id: uuid.UUID, group_id: uuid.UUID,
) -> UserGroup:
    row = UserGroup(user_id=user_id, group_id=group_id)
    db.add(row)
    await db.flush()
    return row


async def get_user_groups(db: AsyncSession, user_id: str) -> list[str]:
    result = await db.execute(
        select(Group.name)
        .join(UserGroup, UserGroup.group_id == Group.id)
        .where(UserGroup.user_id == user_id)
    )
    return list(result.scalars().all())


async def get_user_roles(db: AsyncSession, user_id: str) -> list[str]:
    result = await db.execute(
        select(Role.role_name)
        .join(RoleGroup, RoleGroup.role_id == Role.id)
        .join(UserGroup, UserGroup.group_id == RoleGroup.group_id)
        .where(UserGroup.user_id == user_id)
    )
    return list(result.scalars().all())


async def get_user_clearance_level(db: AsyncSession, user_id) -> int | None:
    """Return the best (lowest) clearance_level across all the user's roles."""
    result = await db.execute(
        select(func.min(Role.clearance_level))
        .join(RoleGroup, RoleGroup.role_id == Role.id)
        .join(UserGroup, UserGroup.group_id == RoleGroup.group_id)
        .where(UserGroup.user_id == user_id)
    )
    return result.scalar_one_or_none()


# Rank order for document/chunk classification (low → high sensitivity). Keep
# in sync with classification_rank() in app/rag/setup.py.
_CLASSIFICATION_RANK = {
    "UNCLASSIFIED": 0,
    "INTERNAL": 1,
    "CONFIDENTIAL": 2,
    "SECRET": 3,
    "TOP_SECRET": 4,
}


async def get_user_max_classification(db: AsyncSession, user_id) -> str:
    """Highest classification the user may read = the max classification_level
    across all their groups. Used as the cached ``max_classification`` JWT claim
    that drives RAG row-level security. Defaults to UNCLASSIFIED (fail closed to
    the lowest visibility) when the user has no groups."""
    rows = (await db.execute(
        select(Group.classification_level)
        .join(UserGroup, UserGroup.group_id == Group.id)
        .where(UserGroup.user_id == user_id)
    )).scalars().all()
    best = "UNCLASSIFIED"
    best_rank = 0
    for level in rows:
        # level may be the Classification enum or its str value.
        name = getattr(level, "value", level)
        rank = _CLASSIFICATION_RANK.get(str(name), 0)
        if rank > best_rank:
            best_rank = rank
            best = str(name)
    return best


async def get_user_collection_ids(db: AsyncSession, user_id) -> list[str]:
    """Document collections the user may retrieve from = the union of the
    collections granted to their groups. Cached as the ``collection_ids``
    JWT claim that drives RAG row-level security. A user whose groups have
    no collection grants gets an empty list — and retrieval returns nothing
    (fail closed; there is deliberately no 'no grants = everything' rule)."""
    from ..models.documents import GroupDocumentCollection

    rows = (await db.execute(
        select(GroupDocumentCollection.document_collection_id)
        .join(UserGroup, UserGroup.group_id == GroupDocumentCollection.group_id)
        .where(UserGroup.user_id == user_id)
        .distinct()
    )).scalars().all()
    return sorted(str(cid) for cid in rows)


async def list_workspace_ids_for_user(
    db: AsyncSession, user_id: uuid.UUID,
) -> list[uuid.UUID]:
    """Workspaces reachable via user → group → workspace membership."""
    result = await db.execute(
        select(GroupWorkspace.workspace_id)
        .join(UserGroup, UserGroup.group_id == GroupWorkspace.group_id)
        .where(UserGroup.user_id == user_id)
        .distinct()
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Refresh-token queries
# ---------------------------------------------------------------------------

async def create_refresh_token_row(
    db: AsyncSession,
    *,
    id: str,
    user_id: str,
    jti: str,
    token_hash: str,
    expires_at: datetime,
) -> RefreshToken:
    row = RefreshToken(
        id=id,
        user_id=user_id,
        jti=jti,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    return row


async def get_refresh_token_by_jti(db: AsyncSession, jti: str) -> RefreshToken | None:
    result = await db.execute(
        select(RefreshToken).where(RefreshToken.jti == jti)
    )
    return result.scalar_one_or_none()


async def get_active_token_ids_for_user(
    db: AsyncSession, user_id: str
) -> list[tuple[str, datetime]]:
    """Return (id, created_at) of all non-revoked tokens, newest first."""
    result = await db.execute(
        select(RefreshToken.id, RefreshToken.created_at)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .order_by(RefreshToken.created_at.desc())
    )
    return list(result.all())


async def revoke_tokens_by_ids(
    db: AsyncSession, token_ids: list[str], revoked_at: datetime
) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.id.in_(token_ids))
        .values(revoked_at=revoked_at)
    )


async def revoke_token_by_jti(
    db: AsyncSession, jti: str, revoked_at: datetime
) -> int:
    """Revoke a single token. Returns number of rows updated."""
    result = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.jti == jti, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=revoked_at)
    )
    return result.rowcount


async def revoke_all_tokens_for_user(
    db: AsyncSession, user_id: str, revoked_at: datetime
) -> int:
    """Revoke every active token for a user. Returns count."""
    result = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=revoked_at)
    )
    return result.rowcount


# ---------------------------------------------------------------------------
# Workspace queries (cached)
# ---------------------------------------------------------------------------

async def get_workspace_by_id(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> Workspace | None:
    cached = _workspace_cache.get(workspace_id)
    if cached is not None:
        return cached
    row = (await db.execute(
        select(Workspace).where(Workspace.id == workspace_id)
    )).scalar_one_or_none()
    _cache_detached(db, row, _workspace_cache, workspace_id)
    return row


async def get_workspace_by_slug(
    db: AsyncSession, slug: str,
) -> Workspace | None:
    """Resolve a workspace by its (case-insensitively unique) slug. Queried
    live rather than via the id cache so callers see current ``published_at``."""
    return (await db.execute(
        select(Workspace).where(func.lower(Workspace.slug) == slug.lower())
    )).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Workspace config (versioned snapshots)
# ---------------------------------------------------------------------------
#
# Every read returns the row with the highest ``version`` for the given
# workspace (the "latest" config). Every write inserts a NEW row with
# ``version = max+1`` and ``is_active=True``; the previous active row is
# flipped to inactive. There is no in-place update of an existing config
# snapshot — the table is intentionally append-only so prior versions can
# be inspected / rolled back later.

async def get_latest_workspace_config(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> WorkspaceConfig | None:
    result = await db.execute(
        select(WorkspaceConfig)
        .where(
            WorkspaceConfig.workspace_id == workspace_id,
            WorkspaceConfig.is_active == True
        )
        .order_by(WorkspaceConfig.version.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_latest_workspace_config_dict(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> dict:
    row = await get_latest_workspace_config(db, workspace_id)
    return dict(row.config or {}) if row else {}


async def write_workspace_config(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    config: dict | None,
) -> WorkspaceConfig:
    """Overwrite the latest workspace config in place.

    Callers should always pass the **full** intended config — this function
    does not merge with the prior version. When a row already exists for the
    workspace, its ``config`` and ``updated_at`` are overwritten and its
    ``version`` is left alone. When no row exists yet, a fresh row is
    inserted at ``version=1``.

    Behaviour rationale: the canvas designer saves the workspace many times
    during normal use; appending a new row every save would balloon the
    table without giving the user any value. Versioning still happens — but
    via an explicit ``bump_workspace_config_version`` call (TBD) when a
    user wants to snapshot the current state, not on every save.
    """
    latest = await get_latest_workspace_config(db, workspace_id)
    payload = dict(config or {})

    if latest is not None:
        latest.config = payload
        latest.is_active = True
        await db.flush()
        return latest

    row = WorkspaceConfig(
        workspace_id=workspace_id,
        config=payload,
        version=1,
        is_active=True,
    )
    db.add(row)
    await db.flush()
    return row


async def list_workspace_data_source_links(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[WorkspaceDataSource]:
    result = await db.execute(
        select(WorkspaceDataSource).where(
            WorkspaceDataSource.workspace_id == workspace_id,
        )
    )
    return list(result.scalars().all())


async def list_workspace_skills(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[Skill]:
    result = await db.execute(
        select(Skill)
        .join(WorkspaceSkill, WorkspaceSkill.skill_id == Skill.id)
        .where(WorkspaceSkill.workspace_id == workspace_id)
        .order_by(Skill.name.asc())
    )
    return list(result.scalars().all())


async def set_workspace_skill_links(
    db: AsyncSession, workspace_id: uuid.UUID, skill_ids: list[uuid.UUID],
) -> None:
    """Replace the workspace's skill links with exactly ``skill_ids`` (deduped).
    Used when actualizing an experiment champion that overrode which skills are
    enabled — the WorkspaceSkill links are what the builder canvas renders."""
    await db.execute(
        delete(WorkspaceSkill).where(WorkspaceSkill.workspace_id == workspace_id)
    )
    for sid in dict.fromkeys(skill_ids):
        db.add(WorkspaceSkill(workspace_id=workspace_id, skill_id=sid))
    await db.flush()


async def list_workspace_prompt_store_links(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[WorkspacePromptStore]:
    result = await db.execute(
        select(WorkspacePromptStore).where(
            WorkspacePromptStore.workspace_id == workspace_id,
        )
    )
    return list(result.scalars().all())


async def get_workspace_llm_provider_link(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    llm_provider_id: uuid.UUID,
) -> WorkspaceLlmProvider | None:
    result = await db.execute(
        select(WorkspaceLlmProvider).where(
            WorkspaceLlmProvider.workspace_id == workspace_id,
            WorkspaceLlmProvider.llm_provider_id == llm_provider_id,
        )
    )
    return result.scalars().first()


async def get_default_workspace_llm_provider_link(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> WorkspaceLlmProvider | None:
    result = await db.execute(
        select(WorkspaceLlmProvider).where(
            WorkspaceLlmProvider.workspace_id == workspace_id,
            WorkspaceLlmProvider.is_default.is_(True),
        )
    )
    return result.scalars().first()


async def get_any_workspace_llm_provider_link(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> WorkspaceLlmProvider | None:
    result = await db.execute(
        select(WorkspaceLlmProvider).where(
            WorkspaceLlmProvider.workspace_id == workspace_id,
        )
    )
    return result.scalars().first()


async def list_workspace_llm_provider_links(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[WorkspaceLlmProvider]:
    result = await db.execute(
        select(WorkspaceLlmProvider).where(
            WorkspaceLlmProvider.workspace_id == workspace_id,
        )
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# LLM / embedding / prompt store (cached)
# ---------------------------------------------------------------------------

async def get_llm_provider_by_id(
    db: AsyncSession, provider_id: uuid.UUID,
) -> LlmProvider | None:
    cached = _llm_provider_cache.get(provider_id)
    if cached is not None:
        return cached
    row = (await db.execute(
        select(LlmProvider).where(LlmProvider.id == provider_id)
    )).scalar_one_or_none()
    _cache_detached(db, row, _llm_provider_cache, provider_id)
    return row


async def get_embedding_provider_by_id(
    db: AsyncSession, provider_id: uuid.UUID,
) -> EmbeddingProvider | None:
    cached = _embedding_provider_cache.get(provider_id)
    if cached is not None:
        return cached
    row = (await db.execute(
        select(EmbeddingProvider).where(EmbeddingProvider.id == provider_id)
    )).scalar_one_or_none()
    _cache_detached(db, row, _embedding_provider_cache, provider_id)
    return row


async def list_system_prompts_for_workspace(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[PromptStore]:
    """Prompts linked to ``workspace_id`` with link type ``system``."""
    return await list_prompts_for_workspace_by_type(db, workspace_id, "system")


async def list_prompts_for_workspace_by_type(
    db: AsyncSession, workspace_id: uuid.UUID, prompt_type: str,
) -> list[PromptStore]:
    """Return the prompts linked to ``workspace_id`` with the given role.

    ``prompt_type`` now lives on the WorkspacePromptStore *link*, not on the
    prompt — the same prompt can be linked to different workspaces (or wired to
    different slots) under different roles. Filter on the link's type, then
    fetch the referenced prompts.
    """
    link_ids = (await db.execute(
        select(WorkspacePromptStore.prompt_store_id).where(
            WorkspacePromptStore.workspace_id == workspace_id,
            WorkspacePromptStore.prompt_type == prompt_type,
        )
    )).scalars().all()
    if not link_ids:
        return []
    result = await db.execute(
        select(PromptStore).where(PromptStore.id.in_(list(link_ids)))
    )
    return sorted(result.scalars().all(), key=lambda p: p.title)


async def list_preamble_prompts_for_workspace(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[PromptStore]:
    """Prompts linked to ``workspace_id`` with link type ``preamble`` —
    LLM-facing directives prepended to the per-turn system block."""
    return await list_prompts_for_workspace_by_type(db, workspace_id, "preamble")


async def list_classifier_prompts_for_workspace(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[PromptStore]:
    """Prompts linked to ``workspace_id`` with link type ``classifier`` —
    override the hard-coded router prompt. Only the first is consumed."""
    return await list_prompts_for_workspace_by_type(db, workspace_id, "classifier")


# ---------------------------------------------------------------------------
# Data source / connector (connector cached)
# ---------------------------------------------------------------------------

async def get_data_source_by_id(
    db: AsyncSession, data_source_id: uuid.UUID,
) -> DataSource | None:
    row = (await db.execute(
        select(DataSource).where(DataSource.id == data_source_id)
    )).scalar_one_or_none()
    return row


async def get_data_connector_by_id(
    db: AsyncSession, connector_id: uuid.UUID,
) -> DataConnector | None:
    cached = _data_connector_cache.get(connector_id)
    if cached is not None:
        return cached
    row = (await db.execute(
        select(DataConnector).where(DataConnector.id == connector_id)
    )).scalar_one_or_none()
    _cache_detached(db, row, _data_connector_cache, connector_id)
    return row


# ---------------------------------------------------------------------------
# Ingestion (1..2 per data source, distinct kind)
# ---------------------------------------------------------------------------

async def get_ingestion_by_id(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> Ingestion | None:
    return (await db.execute(
        select(Ingestion).where(Ingestion.id == ingestion_id)
    )).scalar_one_or_none()


async def get_ingestion_by_data_source_and_kind(
    db: AsyncSession, data_source_id: uuid.UUID, kind: str,
) -> Ingestion | None:
    return (await db.execute(
        select(Ingestion).where(
            Ingestion.data_source_id == data_source_id,
            Ingestion.kind == kind,
        )
    )).scalar_one_or_none()


async def list_ingestions_by_data_source_id(
    db: AsyncSession, data_source_id: uuid.UUID,
) -> list[Ingestion]:
    """Return all ingestions for a data source, ordered rag-then-graph so
    callers can iterate in the run order required for combo mode."""
    result = await db.execute(
        select(Ingestion)
        .where(Ingestion.data_source_id == data_source_id)
        # 'graph' < 'rag' alphabetically, but rag must run first for combos.
        # Use a CASE expression to enforce explicit ordering.
        .order_by(
            (Ingestion.kind != "rag").asc(),
            Ingestion.created_at.asc(),
        )
    )
    return list(result.scalars().all())


async def list_ingestions(db: AsyncSession) -> list[Ingestion]:
    result = await db.execute(select(Ingestion).order_by(Ingestion.created_at.asc()))
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# IngestionConfig — versioned snapshots of per-ingestion settings.
#
# Mirrors the WorkspaceConfig pattern: one row per ingestion, overwritten in
# place on save (`updated_at` bumps, `version` stays put). Versioning is
# intentionally explicit — to be added later when we want immutable snapshots
# for MLflow experiment runs. Until then the latest active row is the truth.
# ---------------------------------------------------------------------------


async def get_latest_ingestion_config(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> IngestionConfig | None:
    result = await db.execute(
        select(IngestionConfig)
        .where(
            IngestionConfig.ingestion_id == ingestion_id,
            IngestionConfig.is_active == True,  # noqa: E712
        )
        .order_by(IngestionConfig.version.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_latest_ingestion_config_dict(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> dict:
    row = await get_latest_ingestion_config(db, ingestion_id)
    return dict(row.config or {}) if row else {}


async def write_ingestion_config(
    db: AsyncSession,
    ingestion_id: uuid.UUID,
    config: dict | None,
) -> IngestionConfig:
    """Overwrite the latest ingestion config in place. Same write semantics
    as :func:`write_workspace_config` — see its docstring for rationale.
    Callers must pass the **full** intended config; this function does not
    merge with prior versions.
    """
    latest = await get_latest_ingestion_config(db, ingestion_id)
    payload = dict(config or {})

    if latest is not None:
        latest.config = payload
        latest.is_active = True
        await db.flush()
        return latest

    row = IngestionConfig(
        ingestion_id=ingestion_id,
        config=payload,
        version=1,
        is_active=True,
    )
    db.add(row)
    await db.flush()
    return row


async def delete_ingestion_configs(
    db: AsyncSession, ingestion_id: uuid.UUID,
) -> int:
    """Hard-delete every IngestionConfig row for an ingestion. Used when the
    parent Ingestion is being removed.
    """
    result = await db.execute(
        delete(IngestionConfig).where(IngestionConfig.ingestion_id == ingestion_id)
    )
    return int(result.rowcount or 0)


# ---------------------------------------------------------------------------
# Documents / chunks (ingestion write paths)
# ---------------------------------------------------------------------------

async def list_documents_by_source_uri(
    db: AsyncSession,
    *,
    source_uri: str,
    data_source_id: uuid.UUID,
    collection_id: uuid.UUID | None = None,
    collection_scoped: bool = False,
) -> list[tuple[uuid.UUID, str]]:
    """Documents matching (source_uri, data_source_id).

    When ``collection_scoped`` is True the lookup is additionally constrained
    to ``Document.collection == collection_id`` (including the NULL case).
    Experiment scratch re-ingests pass this so they get an isolated dedup
    namespace — they never reuse or delete the live collection's documents.
    """
    conditions = [
        Document.source_uri == source_uri,
        Document.data_source_id == data_source_id,
    ]
    if collection_scoped:
        conditions.append(Document.collection == collection_id)
    result = await db.execute(
        select(Document.id, Document.source_hash).where(*conditions)
    )
    return [(row[0], row[1]) for row in result.all()]


async def delete_documents_with_chunks(
    db: AsyncSession, document_ids: list[uuid.UUID],
) -> None:
    if not document_ids:
        return
    await db.execute(delete(Chunk).where(Chunk.document_id.in_(document_ids)))
    await db.execute(delete(Document).where(Document.id.in_(document_ids)))


# ---------------------------------------------------------------------------
# Conversation (thread + messages)
# ---------------------------------------------------------------------------

async def get_thread_by_id(
    db: AsyncSession, thread_id: uuid.UUID,
) -> Thread | None:
    row = (await db.execute(
        select(Thread).where(Thread.id == thread_id)
    )).scalar_one_or_none()
    return row


async def get_last_turn_ord(
    db: AsyncSession, thread_id: uuid.UUID,
) -> int:
    last = (await db.execute(
        select(ThreadMessage.turn_ord)
        .where(ThreadMessage.thread_id == thread_id)
        .order_by(ThreadMessage.turn_ord.desc())
        .limit(1)
    )).scalar()
    return (last or 0) + 1


async def list_thread_messages(
    db: AsyncSession, thread_id: uuid.UUID,
) -> list[ThreadMessage]:
    result = await db.execute(
        select(ThreadMessage)
        .where(ThreadMessage.thread_id == thread_id)
        .order_by(ThreadMessage.turn_ord.asc(), ThreadMessage.created_at.asc())
    )
    return list(result.scalars().all())


async def get_system_thread_message(
    db: AsyncSession, thread_id: uuid.UUID,
) -> ThreadMessage | None:
    return (await db.execute(
        select(ThreadMessage)
        .where(
            ThreadMessage.thread_id == thread_id,
            ThreadMessage.role == "system",
        )
        .order_by(ThreadMessage.turn_ord.asc())
        .limit(1)
    )).scalar_one_or_none()


async def create_thread_stats(
    db: AsyncSession,
    *,
    thread_id: uuid.UUID,
    assistant_message_id: uuid.UUID | None,
    system_message: str,
    user_query: str,
    user_query_enhanced: str | None = None,
    assistant_answer: str,
    retrieval_mode: str | None,
    retrieval_path: str | None,
    tool_calls: list[str],
    chunks_retrieved_vector: list[dict],
    chunks_retrieved_bm25: list[dict],
    llm_provider_id: uuid.UUID | None,
    tokens_in: int,
    tokens_out: int,
    mlflow_run_id: str | None = None,
    mlflow_experiment_id: str | None = None,
    elapsed_ms: int | None = None,
) -> ThreadStats:
    row = ThreadStats(
        thread_id=thread_id,
        assistant_message_id=assistant_message_id,
        system_message=system_message or "",
        user_query=user_query,
        user_query_enhanced=user_query_enhanced,
        assistant_answer=assistant_answer or "",
        retrieval_mode=retrieval_mode,
        retrieval_path=retrieval_path,
        tool_calls=tool_calls or None,
        chunks_retrieved_vector=chunks_retrieved_vector or None,
        chunks_retrieved_bm25=chunks_retrieved_bm25 or None,
        llm_provider_id=llm_provider_id,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        mlflow_run_id=mlflow_run_id,
        mlflow_experiment_id=mlflow_experiment_id,
        elapsed_ms=elapsed_ms,
    )
    db.add(row)
    await db.flush()
    return row


async def get_thread_stats_by_assistant_message_id(
    db: AsyncSession, assistant_message_id: uuid.UUID,
) -> ThreadStats | None:
    return (await db.execute(
        select(ThreadStats)
        .where(ThreadStats.assistant_message_id == assistant_message_id)
        .order_by(ThreadStats.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()


async def list_thread_ratings(
    db: AsyncSession, thread_id: uuid.UUID,
) -> dict[uuid.UUID, int | None]:
    """Return ``{ assistant_message_id: user_rating }`` for every ThreadStats
    row in a thread. When a message has multiple stats rows (one per turn),
    the most-recent row wins — matches
    :func:`get_thread_stats_by_assistant_message_id`'s semantics.
    """
    rows = (await db.execute(
        select(ThreadStats.assistant_message_id, ThreadStats.user_rating)
        .where(
            ThreadStats.thread_id == thread_id,
            ThreadStats.assistant_message_id.is_not(None),
        )
        .order_by(ThreadStats.created_at.asc())
    )).all()
    # asc() ordering means later writes overwrite earlier ones in the dict.
    return {msg_id: rating for msg_id, rating in rows}


async def get_workspace_stats_summary_for_user(
    db: AsyncSession, *, user_id: uuid.UUID,
) -> dict[uuid.UUID, dict[str, float | int | None]]:
    """Per-workspace averaged turn stats across the calling user's own threads.

    Joins ``ThreadStats`` → ``Thread`` so each stats row is attributed to the
    thread's workspace, then groups by workspace. Only the user's own threads
    are counted, matching the playground's per-user thread visibility. Returns
    ``{ workspace_id: {turns, avg_tokens_in, avg_tokens_out, avg_elapsed_ms,
    avg_rating} }``. ``avg_rating`` is the mean of recorded 0/1 ratings (i.e.
    the thumbs-up fraction); rows with no rating are excluded from that mean
    but still counted in ``turns``.
    """
    rows = (await db.execute(
        select(
            Thread.workspace_id,
            func.count().label("turns"),
            func.avg(ThreadStats.tokens_in).label("avg_tokens_in"),
            func.avg(ThreadStats.tokens_out).label("avg_tokens_out"),
            func.avg(ThreadStats.elapsed_ms).label("avg_elapsed_ms"),
            func.avg(ThreadStats.user_rating).label("avg_rating"),
        )
        .join(Thread, Thread.id == ThreadStats.thread_id)
        .where(Thread.user_id == user_id)
        .group_by(Thread.workspace_id)
    )).all()
    return {
        r.workspace_id: {
            "turns": int(r.turns or 0),
            "avg_tokens_in": float(r.avg_tokens_in) if r.avg_tokens_in is not None else None,
            "avg_tokens_out": float(r.avg_tokens_out) if r.avg_tokens_out is not None else None,
            "avg_elapsed_ms": float(r.avg_elapsed_ms) if r.avg_elapsed_ms is not None else None,
            "avg_rating": float(r.avg_rating) if r.avg_rating is not None else None,
        }
        for r in rows
    }


async def set_thread_stats_user_rating(
    db: AsyncSession,
    *,
    assistant_message_id: uuid.UUID,
    rating: int | None,
) -> ThreadStats | None:
    """Set ``user_rating`` on the ThreadStats row that summarises a given
    assistant turn. Returns the updated row, or ``None`` if no stats row
    exists for that message yet (e.g. older threads predating stats writes).
    """
    row = await get_thread_stats_by_assistant_message_id(db, assistant_message_id)
    if row is None:
        return None
    row.user_rating = rating
    await db.flush()
    return row


async def delete_thread_messages(
    db: AsyncSession, thread_id: uuid.UUID,
) -> int:
    """Delete every ``ThreadMessage`` row in a thread; keep the ``Thread``
    itself and any ``ThreadStats`` history. Returns the number of rows deleted.
    """
    result = await db.execute(
        delete(ThreadMessage).where(ThreadMessage.thread_id == thread_id)
    )
    return int(result.rowcount or 0)


async def insert_system_event(
    db: AsyncSession,
    *,
    source: str,
    level: str,
    message: str,
) -> SystemEvent:
    """Insert one ``SystemEvent`` row. Caller owns commit/rollback — the
    logger sink creates its own short-lived session and commits there so the
    chat-path session never carries logger-side work."""
    row = SystemEvent(source=source, level=level, message=message)
    db.add(row)
    await db.flush()
    return row


async def list_recent_system_events(
    db: AsyncSession,
    *,
    limit: int = 20,
    levels: tuple[str, ...] = ("warning", "error"),
) -> list[SystemEvent]:
    """Most-recent-first SystemEvent log, filtered to interesting levels.
    Defaults to warning+error so the dashboard alert widget can show the
    list verbatim; pass ``levels=()`` to disable filtering."""
    stmt = select(SystemEvent).order_by(SystemEvent.created_at.desc())
    if levels:
        stmt = stmt.where(SystemEvent.level.in_(levels))
    stmt = stmt.limit(max(1, min(limit, 200)))
    return list((await db.execute(stmt)).scalars().all())


async def insert_app_log(
    db: AsyncSession,
    *,
    source: str,
    level: str,
    message: str,
    document_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    thread_id: uuid.UUID | None = None,
    data_source_id: uuid.UUID | None = None,
    ingestion_id: uuid.UUID | None = None,
    experiment_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    context: dict | None = None,
) -> AppLog:
    """Insert one ``runtime.app_log`` row. Caller owns commit/rollback — the
    logger sink creates its own short-lived session and commits there so the
    calling code path never carries logger-side work. Every link field is
    optional; unset ones stay NULL."""
    row = AppLog(
        source=source,
        level=level,
        message=message,
        document_id=document_id,
        run_id=run_id,
        workspace_id=workspace_id,
        thread_id=thread_id,
        data_source_id=data_source_id,
        ingestion_id=ingestion_id,
        experiment_id=experiment_id,
        user_id=user_id,
        context=context,
    )
    db.add(row)
    await db.flush()
    return row


async def list_recent_app_logs(
    db: AsyncSession,
    *,
    limit: int = 20,
    levels: tuple[str, ...] = ("warning", "error"),
) -> list[AppLog]:
    """Most-recent-first ``runtime.app_log`` rows, filtered to interesting
    levels. Defaults to warning+error so the dashboard alert widget can show
    the list verbatim; pass ``levels=()`` to disable filtering."""
    stmt = select(AppLog).order_by(AppLog.created_at.desc())
    if levels:
        stmt = stmt.where(AppLog.level.in_(levels))
    stmt = stmt.limit(max(1, min(limit, 200)))
    return list((await db.execute(stmt)).scalars().all())
