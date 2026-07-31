import json
import secrets
import uuid
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.auth import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_EXPIRE_DAYS,
    REFRESH_TOKEN_ABSOLUTE_LIMIT,
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    verify_password,
    _utcnow,
    _hash_token,
)
from ....core.auth import get_password_hash, generate_api_key
from ....orm.repository.database import (
    create_refresh_token_row,
    create_user_group,
    get_active_token_ids_for_user,
    get_group_by_id,
    get_group_by_name,
    get_refresh_token_by_jti,
    get_role_by_id,
    get_role_by_name,
    get_user_by_email,
    get_user_by_id,
    get_user_clearance_level,
    get_user_collection_ids,
    get_user_groups,
    get_user_max_classification,
    get_user_roles,
    list_roles as list_roles_repo,
    revoke_all_tokens_for_user,
    revoke_token_by_jti,
    revoke_tokens_by_ids,
    root_user_exists,
)
from ....orm.models.auth import Group, Role, RoleGroup, User, UserGroup
from ....orm.models.documents import (
    Classification,
    DocumentCollection,
    GroupDocumentCollection,
)
from ....orm.models.workspace import GroupWorkspace, Workspace
from ....orm.pydantic.auth import (
    GroupDocumentCollectionResponse,
    GroupListResponse,
    GroupResponse,
    GroupRoleResponse,
    GroupWorkspaceResponse,
    RoleResponse,
    ApiKeyResponse,
    UserGroupResponse,
    UserListResponse,
    UserResponse,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _build_token_payload(db: AsyncSession, user) -> dict:
    groups = await get_user_groups(db, user.id)
    roles = await get_user_roles(db, user.id)
    clearance_level = await get_user_clearance_level(db, user.id)
    max_classification = await get_user_max_classification(db, user.id)
    collection_ids = await get_user_collection_ids(db, user.id)
    return {
        "sub": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "groups": list(set(groups)),
        "roles": list(set(roles)),
        "clearance_level": clearance_level,
        # Cached max classification across the user's groups; drives RAG RLS so
        # retrieval needs no per-query group lookup.
        "max_classification": max_classification,
        # Document collections granted via the user's groups; empty means
        # retrieval returns nothing (no 'no grants = everything' rule).
        "collection_ids": collection_ids,
        "is_root": user.is_root,
    }


async def _store_refresh_token(
    db: AsyncSession, *, user_id: str, jti: str, raw_token: str, expires_at,
):
    await create_refresh_token_row(
        db,
        id=uuid4(),
        user_id=user_id,
        jti=jti,
        token_hash=_hash_token(raw_token),
        expires_at=expires_at,
    )

    # Enforce per-user active token limit
    active = await get_active_token_ids_for_user(db, user_id)
    if len(active) > REFRESH_TOKEN_ABSOLUTE_LIMIT:
        stale_ids = [r[0] for r in active[REFRESH_TOKEN_ABSOLUTE_LIMIT:]]
        await revoke_tokens_by_ids(db, stale_ids, _utcnow())


async def _revoke_family(db: AsyncSession, start_jti: str) -> None:
    """Walk the replaced_by_jti chain and revoke every token in the family."""
    visited: set[str] = set()
    current_jti = start_jti

    while current_jti and current_jti not in visited:
        visited.add(current_jti)
        row = await get_refresh_token_by_jti(db, current_jti)
        if row is None:
            break
        if row.revoked_at is None:
            row.revoked_at = _utcnow()
        current_jti = row.replaced_by_jti

    await db.flush()


# ---------------------------------------------------------------------------
# Public service functions (called by the router)
# ---------------------------------------------------------------------------

async def login_user(db: AsyncSession, *, email: str, password: str) -> tuple[str, str]:
    """Authenticate and return (access_token, raw_refresh_token)."""
    user = await get_user_by_email(db, email)

    if user is None or not user.hashed_password or not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Only 'active' accounts may log in. Checked after the password so
    # account state is never revealed to someone without the credentials.
    if user.status != "active":
        detail = {
            "invited": "This account hasn't accepted its invite yet.",
            "accepted": "This account is awaiting activation by an administrator.",
            "blocked": "This account has been blocked.",
        }.get(user.status, "Account is disabled")
        raise HTTPException(status_code=403, detail=detail)

    payload = await _build_token_payload(db, user)

    access_token = create_access_token(payload)
    raw_refresh, jti = create_refresh_token(payload)

    await _store_refresh_token(
        db,
        user_id=user.id,
        jti=jti,
        raw_token=raw_refresh,
        expires_at=_utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS),
    )
    await db.commit()

    return access_token, raw_refresh


async def refresh_tokens(db: AsyncSession, *, raw_refresh_token: str) -> tuple[str, str]:
    """Rotate refresh token and return (new_access, new_raw_refresh)."""
    claims = decode_refresh_token(raw_refresh_token)
    old_jti = claims.get("jti")
    if not old_jti:
        raise HTTPException(status_code=401, detail="Malformed refresh token")

    user_id = claims["sub"]
    user = await get_user_by_id(db, user_id)
    if user is None or user.status != "active":
        raise HTTPException(status_code=401, detail="User not found or disabled")

    # --- Rotate the token ---
    old_row = await get_refresh_token_by_jti(db, old_jti)
    if old_row is None:
        raise HTTPException(status_code=401, detail="Unknown refresh token")

    # Reuse detection
    if old_row.revoked_at is not None:
        await _revoke_family(db, start_jti=old_jti)
        await db.commit()
        raise HTTPException(
            status_code=401,
            detail="Refresh token reuse detected — all sessions revoked",
        )

    if old_row.token_hash != _hash_token(raw_refresh_token):
        raise HTTPException(status_code=401, detail="Token mismatch")

    payload = await _build_token_payload(db, user)
    new_raw, new_jti = create_refresh_token(payload)
    expire = _utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    # Revoke old, link to new
    old_row.revoked_at = _utcnow()
    old_row.replaced_by_jti = new_jti

    await _store_refresh_token(
        db, user_id=user_id, jti=new_jti, raw_token=new_raw, expires_at=expire
    )
    new_access = create_access_token(payload)
    await db.commit()

    return new_access, new_raw


async def logout_user(db: AsyncSession, *, raw_refresh_token: str | None) -> None:
    """Revoke the current refresh token (best-effort)."""
    if raw_refresh_token:
        try:
            claims = decode_refresh_token(raw_refresh_token)
            jti = claims.get("jti")
            if jti:
                await revoke_token_by_jti(db, jti, _utcnow())
        except HTTPException:
            pass  # token already expired/revoked — still clear cookies
    await db.commit()


async def logout_all_sessions(db: AsyncSession, *, user_id: str) -> int:
    """Revoke every active refresh token for the user. Returns count."""
    count = await revoke_all_tokens_for_user(db, user_id, _utcnow())
    await db.commit()
    return count


async def create_new_group(
    db: AsyncSession,
    *,
    name: str,
    description: str,
    classification_level: str,
    parent_group_id: uuid.UUID | None,
    is_fixed: bool,
    workspaces: list[uuid.UUID],
    roles: list[uuid.UUID],
    document_collections: list[uuid.UUID],
) -> GroupResponse:
    existing = await get_group_by_name(db, name)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Group name already exists")

    classification = _parse_classification(classification_level)
    if parent_group_id is not None:
        await _ensure_parent_group(db, parent_group_id)

    group = Group(
        name=name,
        description=description,
        classification_level=classification,
        parent_group_id=parent_group_id,
        is_fixed=is_fixed,
    )
    db.add(group)
    await db.flush()
    await _sync_group_workspaces(db, group.id, workspaces)
    await _sync_group_roles(db, group.id, roles)
    await _sync_group_document_collections(db, group.id, document_collections)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Group name already exists") from exc

    return await get_security_group(db, group.id)


def _parse_classification(value: str) -> Classification:
    try:
        return Classification(value)
    except ValueError as exc:
        valid = ", ".join(item.value for item in Classification)
        raise HTTPException(
            status_code=400,
            detail=f"Invalid classification level. Expected one of: {valid}",
        ) from exc


async def _ensure_parent_group(db: AsyncSession, parent_group_id: uuid.UUID) -> None:
    parent = await get_group_by_id(db, parent_group_id)
    if parent is None:
        raise HTTPException(status_code=404, detail="Parent group not found")


async def _ensure_workspaces_exist(
    db: AsyncSession,
    workspace_ids: list[uuid.UUID],
) -> None:
    unique_ids = list(dict.fromkeys(workspace_ids))
    if not unique_ids:
        return

    result = await db.execute(select(Workspace.id).where(Workspace.id.in_(unique_ids)))
    found = set(result.scalars().all())
    missing = [str(workspace_id) for workspace_id in unique_ids if workspace_id not in found]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"Workspace not found: {', '.join(missing)}",
        )


async def _sync_group_workspaces(
    db: AsyncSession,
    group_id: uuid.UUID,
    workspace_ids: list[uuid.UUID],
) -> None:
    await _ensure_workspaces_exist(db, workspace_ids)
    await db.execute(delete(GroupWorkspace).where(GroupWorkspace.group_id == group_id))
    for workspace_id in dict.fromkeys(workspace_ids):
        db.add(GroupWorkspace(group_id=group_id, workspace_id=workspace_id))


async def _workspace_ids_for_group(
    db: AsyncSession,
    group_id: uuid.UUID,
) -> list[uuid.UUID]:
    result = await db.execute(
        select(GroupWorkspace.workspace_id)
        .where(GroupWorkspace.group_id == group_id)
        .order_by(GroupWorkspace.workspace_id.asc())
    )
    return list(result.scalars().all())


async def _ensure_roles_exist(
    db: AsyncSession,
    role_ids: list[uuid.UUID],
) -> None:
    unique_ids = list(dict.fromkeys(role_ids))
    if not unique_ids:
        return
    result = await db.execute(select(Role.id).where(Role.id.in_(unique_ids)))
    found = set(result.scalars().all())
    missing = [str(role_id) for role_id in unique_ids if role_id not in found]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"Role not found: {', '.join(missing)}",
        )


async def _sync_group_roles(
    db: AsyncSession,
    group_id: uuid.UUID,
    role_ids: list[uuid.UUID],
) -> None:
    """Replace the group's role links with the given set. Mirrors
    :func:`_sync_group_workspaces`."""
    await _ensure_roles_exist(db, role_ids)
    await db.execute(delete(RoleGroup).where(RoleGroup.group_id == group_id))
    for role_id in dict.fromkeys(role_ids):
        db.add(RoleGroup(role_id=role_id, group_id=group_id))


async def _role_ids_for_group(
    db: AsyncSession,
    group_id: uuid.UUID,
) -> list[uuid.UUID]:
    result = await db.execute(
        select(RoleGroup.role_id)
        .where(RoleGroup.group_id == group_id)
        .order_by(RoleGroup.role_id.asc())
    )
    return list(result.scalars().all())


async def _ensure_document_collections_exist(
    db: AsyncSession,
    collection_ids: list[uuid.UUID],
) -> None:
    unique_ids = list(dict.fromkeys(collection_ids))
    if not unique_ids:
        return
    result = await db.execute(
        select(DocumentCollection.id).where(DocumentCollection.id.in_(unique_ids))
    )
    found = set(result.scalars().all())
    missing = [str(collection_id) for collection_id in unique_ids if collection_id not in found]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"Document collection not found: {', '.join(missing)}",
        )


async def _sync_group_document_collections(
    db: AsyncSession,
    group_id: uuid.UUID,
    collection_ids: list[uuid.UUID],
) -> None:
    """Replace the group's document-collection links with the given set.

    Mirrors :func:`_sync_group_workspaces` — gives per-collection (document
    level) access control on top of the coarser group/workspace boundary.
    """
    await _ensure_document_collections_exist(db, collection_ids)
    await db.execute(
        delete(GroupDocumentCollection).where(GroupDocumentCollection.group_id == group_id)
    )
    for collection_id in dict.fromkeys(collection_ids):
        db.add(
            GroupDocumentCollection(
                group_id=group_id,
                document_collection_id=collection_id,
            )
        )


async def _document_collection_ids_for_group(
    db: AsyncSession,
    group_id: uuid.UUID,
) -> list[uuid.UUID]:
    result = await db.execute(
        select(GroupDocumentCollection.document_collection_id)
        .where(GroupDocumentCollection.group_id == group_id)
        .order_by(GroupDocumentCollection.document_collection_id.asc())
    )
    return list(result.scalars().all())


async def _group_or_404(db: AsyncSession, group_id: uuid.UUID) -> Group:
    group = await get_group_by_id(db, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found")
    return group


async def get_security_group(db: AsyncSession, group_id: uuid.UUID) -> GroupResponse:
    group = await _group_or_404(db, group_id)
    return GroupResponse(
        id=group.id,
        name=group.name,
        description=group.description,
        classification_level=group.classification_level.value,
        parent_group_id=group.parent_group_id,
        is_fixed=group.is_fixed,
        workspaces=await _workspace_ids_for_group(db, group.id),
        roles=await _role_ids_for_group(db, group.id),
        document_collections=await _document_collection_ids_for_group(db, group.id),
    )


async def list_all_roles(db: AsyncSession) -> list[RoleResponse]:
    rows = await list_roles_repo(db)
    return [
        RoleResponse(
            id=row.id,
            name=row.role_name,
            description=row.role_description,
            clearance_level=row.clearance_level,
        )
        for row in rows
    ]


async def list_security_groups(db: AsyncSession) -> list[GroupListResponse]:
    user_counts_result = await db.execute(
        select(UserGroup.group_id, func.count(UserGroup.user_id))
        .group_by(UserGroup.group_id)
    )
    user_counts = {
        group_id: int(count)
        for group_id, count in user_counts_result.all()
    }

    workspace_rows = await db.execute(
        select(
            GroupWorkspace.group_id,
            Workspace.id,
            Workspace.name,
            Workspace.slug,
        )
        .join(Workspace, Workspace.id == GroupWorkspace.workspace_id)
        .order_by(Workspace.name.asc())
    )
    workspaces_by_group: dict[uuid.UUID, list[GroupWorkspaceResponse]] = {}
    for group_id, workspace_id, workspace_name, workspace_slug in workspace_rows.all():
        workspaces_by_group.setdefault(group_id, []).append(
            GroupWorkspaceResponse(
                id=workspace_id,
                name=workspace_name,
                slug=workspace_slug,
            )
        )

    role_rows = await db.execute(
        select(
            RoleGroup.group_id,
            Role.id,
            Role.role_name,
            Role.clearance_level,
        )
        .join(Role, Role.id == RoleGroup.role_id)
        .order_by(Role.clearance_level.asc(), Role.role_name.asc())
    )
    roles_by_group: dict[uuid.UUID, list[GroupRoleResponse]] = {}
    for group_id, role_id, role_name, clearance_level in role_rows.all():
        roles_by_group.setdefault(group_id, []).append(
            GroupRoleResponse(
                id=role_id,
                name=role_name,
                clearance_level=clearance_level,
            )
        )

    collection_rows = await db.execute(
        select(
            GroupDocumentCollection.group_id,
            DocumentCollection.id,
            DocumentCollection.collection_name,
        )
        .join(
            DocumentCollection,
            DocumentCollection.id == GroupDocumentCollection.document_collection_id,
        )
        .order_by(DocumentCollection.collection_name.asc())
    )
    collections_by_group: dict[uuid.UUID, list[GroupDocumentCollectionResponse]] = {}
    for group_id, collection_id, collection_name in collection_rows.all():
        collections_by_group.setdefault(group_id, []).append(
            GroupDocumentCollectionResponse(
                id=collection_id,
                name=collection_name,
            )
        )

    groups = list(
        (
            await db.execute(
                select(Group).order_by(Group.name.asc())
            )
        ).scalars().all()
    )
    names_by_id = {group.id: group.name for group in groups}

    return [
        GroupListResponse(
            id=group.id,
            name=group.name,
            description=group.description,
            classification_level=group.classification_level.value,
            parent_group_id=group.parent_group_id,
            parent_group_name=names_by_id.get(group.parent_group_id),
            is_fixed=group.is_fixed,
            user_count=user_counts.get(group.id, 0),
            workspaces=workspaces_by_group.get(group.id, []),
            roles=roles_by_group.get(group.id, []),
            document_collections=collections_by_group.get(group.id, []),
        )
        for group in groups
    ]


async def update_security_group(
    db: AsyncSession,
    group_id: uuid.UUID,
    *,
    name: str | None,
    description: str | None,
    classification_level: str | None,
    parent_group_id: uuid.UUID | None,
    is_fixed: bool | None,
    workspaces: list[uuid.UUID] | None,
    roles: list[uuid.UUID] | None,
    document_collections: list[uuid.UUID] | None,
) -> GroupResponse:
    group = await _group_or_404(db, group_id)

    if name is not None:
        existing = await get_group_by_name(db, name)
        if existing is not None and existing.id != group_id:
            raise HTTPException(status_code=409, detail="Group name already exists")
        group.name = name
    if description is not None:
        group.description = description
    if classification_level is not None:
        group.classification_level = _parse_classification(classification_level)
    if parent_group_id == group_id:
        raise HTTPException(status_code=400, detail="A group cannot be its own parent")
    if parent_group_id is not None:
        await _ensure_parent_group(db, parent_group_id)
    group.parent_group_id = parent_group_id
    if is_fixed is not None:
        group.is_fixed = is_fixed
    if workspaces is not None:
        await _sync_group_workspaces(db, group_id, workspaces)
    if roles is not None:
        await _sync_group_roles(db, group_id, roles)
    if document_collections is not None:
        await _sync_group_document_collections(db, group_id, document_collections)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Group name already exists") from exc

    return await get_security_group(db, group_id)


async def delete_security_group(db: AsyncSession, group_id: uuid.UUID) -> None:
    """Delete a group and its links. Fixed groups are system-managed
    (e.g. Administrators) and refuse deletion.

    Members simply lose the group's grants at their next token refresh —
    same lag as any other group edit, so no session revocation here.
    """
    group = await _group_or_404(db, group_id)
    if group.is_fixed:
        raise HTTPException(
            status_code=409,
            detail="This group is fixed and cannot be deleted.",
        )

    # Link rows first: only user_group has ON DELETE CASCADE in the DB;
    # role/workspace/collection links would otherwise linger (or, for
    # role_group, block the delete outright).
    await db.execute(delete(UserGroup).where(UserGroup.group_id == group_id))
    await db.execute(delete(RoleGroup).where(RoleGroup.group_id == group_id))
    await db.execute(delete(GroupWorkspace).where(GroupWorkspace.group_id == group_id))
    await db.execute(
        delete(GroupDocumentCollection).where(GroupDocumentCollection.group_id == group_id)
    )
    # Subgroups survive as top-level groups rather than pointing at a ghost.
    await db.execute(
        update(Group)
        .where(Group.parent_group_id == group_id)
        .values(parent_group_id=None)
    )
    await db.delete(group)
    await db.commit()


async def _ensure_groups_exist(
    db: AsyncSession,
    group_ids: list[uuid.UUID],
) -> None:
    unique_ids = list(dict.fromkeys(group_ids))
    if not unique_ids:
        return

    result = await db.execute(select(Group.id).where(Group.id.in_(unique_ids)))
    found = set(result.scalars().all())
    missing = [str(group_id) for group_id in unique_ids if group_id not in found]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"Group not found: {', '.join(missing)}",
        )


async def _sync_user_groups(
    db: AsyncSession,
    user_id: uuid.UUID,
    group_ids: list[uuid.UUID],
) -> None:
    await _ensure_groups_exist(db, group_ids)
    await db.execute(delete(UserGroup).where(UserGroup.user_id == user_id))
    for group_id in dict.fromkeys(group_ids):
        db.add(UserGroup(user_id=user_id, group_id=group_id))


async def _group_ids_for_user(
    db: AsyncSession,
    user_id: uuid.UUID,
) -> list[uuid.UUID]:
    result = await db.execute(
        select(UserGroup.group_id)
        .where(UserGroup.user_id == user_id)
        .order_by(UserGroup.group_id.asc())
    )
    return list(result.scalars().all())


async def _user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await get_user_by_id(db, str(user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def get_security_user(db: AsyncSession, user_id: uuid.UUID) -> UserResponse:
    user = await _user_or_404(db, user_id)
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        status=user.status,
        groups=await _group_ids_for_user(db, user.id),
        allow_api=user.allow_api,
        api_key_prefix=user.api_key_prefix,
    )


async def list_security_users(db: AsyncSession) -> list[UserListResponse]:
    group_rows = await db.execute(
        select(
            UserGroup.user_id,
            Group.id,
            Group.name,
            Group.classification_level,
        )
        .join(Group, Group.id == UserGroup.group_id)
        .order_by(Group.name.asc())
    )
    groups_by_user: dict[uuid.UUID, list[UserGroupResponse]] = {}
    for user_id, group_id, group_name, classification_level in group_rows.all():
        groups_by_user.setdefault(user_id, []).append(
            UserGroupResponse(
                id=group_id,
                name=group_name,
                classification_level=classification_level.value,
            )
        )

    users = list(
        (
            await db.execute(
                select(User).order_by(User.full_name.asc().nullslast(), User.email.asc())
            )
        ).scalars().all()
    )

    return [
        UserListResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            status=user.status,
            groups=groups_by_user.get(user.id, []),
            allow_api=user.allow_api,
            api_key_prefix=user.api_key_prefix,
        )
        for user in users
    ]


# Invited users have this long to open their link and set a password;
# after that an admin re-invites them (which mints a fresh token).
INVITE_TTL_DAYS = 7


def _normalize_email(email: str) -> str:
    """Email is the login identifier: stored and compared lowercased, any
    domain accepted."""
    return email.strip().lower()


async def invite_new_user(
    db: AsyncSession,
    *,
    email: str,
    full_name: str | None,
    group_ids: list[uuid.UUID],
    allow_api: bool = False,
) -> tuple[UserResponse, str, datetime]:
    """Create an 'invited' account; returns (user, raw_token, expires_at).

    The raw token is returned exactly once; only its hash is stored. The
    admin passes the resulting link to the invitee out-of-band."""
    email = _normalize_email(email)
    existing = await get_user_by_email(db, email)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    await _ensure_groups_exist(db, group_ids)
    raw_token = secrets.token_urlsafe(32)
    expires_at = _utcnow() + timedelta(days=INVITE_TTL_DAYS)
    user = User(
        email=email,
        full_name=full_name,
        hashed_password=None,
        status="invited",
        invite_token_hash=_hash_token(raw_token),
        invite_expires_at=expires_at,
        allow_api=allow_api,
    )
    db.add(user)
    await db.flush()
    await _sync_user_groups(db, user.id, group_ids)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from exc

    return await get_security_user(db, user.id), raw_token, expires_at


async def regenerate_invite(
    db: AsyncSession, user_id: uuid.UUID,
) -> tuple[User, str, datetime]:
    """Mint a fresh invite token for a still-invited account (lost/expired
    link). Returns (user, raw_token, expires_at)."""
    user = await _user_or_404(db, user_id)
    if user.status != "invited":
        raise HTTPException(
            status_code=409,
            detail="Only accounts still in 'invited' status can be re-invited.",
        )
    raw_token = secrets.token_urlsafe(32)
    user.invite_token_hash = _hash_token(raw_token)
    user.invite_expires_at = _utcnow() + timedelta(days=INVITE_TTL_DAYS)
    await db.commit()
    return user, raw_token, user.invite_expires_at


async def send_invite_email(
    *,
    to: str,
    full_name: str | None,
    base_url: str,
    raw_token: str,
    expires_at: datetime,
) -> tuple[bool, str | None]:
    """Compose and send the invite mail via the configured SMTP settings.

    Returns ``(sent, error)`` rather than raising: the account is already
    created at this point, so a mail failure downgrades to a manual-share
    fallback instead of failing the request."""
    from ....core.mailer import MailerError, send_mail

    link = f"{base_url.rstrip('/')}/invite/{raw_token}"
    greeting = f"Hello {full_name.strip()}," if full_name and full_name.strip() else "Hello,"
    body = (
        f"{greeting}\n\n"
        "You've been invited to Vantage. Open the link below to accept the\n"
        "invitation and choose your password:\n\n"
        f"{link}\n\n"
        f"The link expires on {expires_at.strftime('%Y-%m-%d %H:%M UTC')}. Once you've accepted,\n"
        "an administrator will activate your account.\n\n"
        "If you weren't expecting this email, you can safely ignore it.\n"
    )
    try:
        await send_mail(to, "You're invited to Vantage", body)
        return True, None
    except MailerError as exc:
        return False, str(exc)


async def _invite_user_by_token(db: AsyncSession, token: str) -> User:
    result = await db.execute(
        select(User).where(User.invite_token_hash == _hash_token(token))
    )
    user = result.scalar_one_or_none()
    if user is None or user.status != "invited":
        raise HTTPException(status_code=404, detail="Invite not found.")
    if user.invite_expires_at is None or user.invite_expires_at < _utcnow():
        raise HTTPException(
            status_code=410,
            detail="This invite has expired — ask your administrator for a new one.",
        )
    return user


async def get_invite_info(db: AsyncSession, token: str) -> User:
    """Validate an invite token for the public accept page."""
    return await _invite_user_by_token(db, token)


async def accept_invite(
    db: AsyncSession, token: str, *, password: str, full_name: str | None,
) -> None:
    """Invitee sets their password → status 'accepted'. An administrator
    still has to flip the account to 'active' before it can log in."""
    user = await _invite_user_by_token(db, token)
    user.hashed_password = get_password_hash(password)
    if full_name and full_name.strip():
        user.full_name = full_name.strip()
    user.status = "accepted"
    user.invite_token_hash = None
    user.invite_expires_at = None
    await db.commit()


# Reset links are short-lived: long enough to fetch the mail, short enough
# that a leaked mailbox doesn't stay a skeleton key.
RESET_TTL_MINUTES = 60


async def request_password_reset(
    db: AsyncSession, *, email: str,
) -> tuple[User, str, datetime] | None:
    """Mint a one-time reset token for an active account.

    Returns ``(user, raw_token, expires_at)``, or ``None`` when the email
    doesn't map to a resettable account. The caller must respond identically
    either way so the endpoint never confirms whether an email is registered.
    Re-requesting overwrites any earlier token — only the newest link works.
    """
    user = await get_user_by_email(db, _normalize_email(email))
    # Only 'active' accounts are resettable: invited/accepted ones have no
    # usable login yet (their path is the invite link), blocked stay blocked.
    if user is None or user.status != "active":
        return None
    raw_token = secrets.token_urlsafe(32)
    expires_at = _utcnow() + timedelta(minutes=RESET_TTL_MINUTES)
    user.reset_token_hash = _hash_token(raw_token)
    user.reset_expires_at = expires_at
    await db.commit()
    return user, raw_token, expires_at


async def send_reset_email(
    *,
    to: str,
    full_name: str | None,
    base_url: str,
    raw_token: str,
    expires_at: datetime,
) -> tuple[bool, str | None]:
    """Compose and send the password-reset mail via the configured SMTP
    settings. Returns ``(sent, error)`` like :func:`send_invite_email`."""
    from ....core.mailer import MailerError, send_mail

    link = f"{base_url.rstrip('/')}/reset/{raw_token}"
    greeting = f"Hello {full_name.strip()}," if full_name and full_name.strip() else "Hello,"
    body = (
        f"{greeting}\n\n"
        "A password reset was requested for your Vantage account. Open the\n"
        "link below to choose a new password:\n\n"
        f"{link}\n\n"
        f"The link expires on {expires_at.strftime('%Y-%m-%d %H:%M UTC')} and can be used once.\n\n"
        "If you didn't request this, you can safely ignore this email — your\n"
        "password stays unchanged.\n"
    )
    try:
        await send_mail(to, "Reset your Vantage password", body)
        return True, None
    except MailerError as exc:
        return False, str(exc)


async def _reset_user_by_token(db: AsyncSession, token: str) -> User:
    result = await db.execute(
        select(User).where(User.reset_token_hash == _hash_token(token))
    )
    user = result.scalar_one_or_none()
    if user is None or user.status != "active":
        raise HTTPException(status_code=404, detail="Reset link not found.")
    if user.reset_expires_at is None or user.reset_expires_at < _utcnow():
        raise HTTPException(
            status_code=410,
            detail="This reset link has expired — request a new one from the sign-in page.",
        )
    return user


async def get_reset_info(db: AsyncSession, token: str) -> User:
    """Validate a reset token for the public reset page."""
    return await _reset_user_by_token(db, token)


async def reset_password(db: AsyncSession, token: str, *, password: str) -> None:
    """Consume the reset token and set the new password. Every refresh
    session is revoked — whoever holds the mailbox now owns the account, so
    older sessions (possibly the reason for the reset) must die."""
    user = await _reset_user_by_token(db, token)
    user.hashed_password = get_password_hash(password)
    user.reset_token_hash = None
    user.reset_expires_at = None
    await revoke_all_tokens_for_user(db, str(user.id), _utcnow())
    await db.commit()


async def update_security_user(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    email: str | None,
    full_name: str | None,
    password: str | None,
    status: str | None,
    groups: list[uuid.UUID] | None,
    allow_api: bool | None = None,
) -> UserResponse:
    user = await _user_or_404(db, user_id)

    if email is not None:
        email = _normalize_email(email)
        existing = await get_user_by_email(db, email)
        if existing is not None and existing.id != user_id:
            raise HTTPException(status_code=409, detail="Email already registered")
        user.email = email
    if full_name is not None:
        user.full_name = full_name
    if password:
        user.hashed_password = get_password_hash(password)
    if status is not None and status != user.status:
        was_active = user.status == "active"
        user.status = status
        # Deactivating (block, or back to a pre-active state) kicks the
        # user's sessions; access tokens age out within minutes.
        if was_active:
            await revoke_all_tokens_for_user(db, str(user_id), _utcnow())
    if allow_api is not None:
        # Toggling off leaves any existing key intact-but-inert (the API
        # dependency gates on allow_api); re-enabling needs no re-issue.
        user.allow_api = allow_api
    if groups is not None:
        await _sync_user_groups(db, user_id, groups)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from exc

    return await get_security_user(db, user_id)


# ---------------------------------------------------------------------------
# Self-service profile
# ---------------------------------------------------------------------------

async def update_own_profile(
    db: AsyncSession,
    user_id: str,
    *,
    full_name: str | None,
    current_password: str | None,
    new_password: str | None,
) -> None:
    """Let a signed-in user change their own name and password.

    Password changes require the current password — the session cookie
    alone must not be enough to lock the real owner out."""
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if new_password:
        if (
            not user.hashed_password
            or not current_password
            or not verify_password(current_password, user.hashed_password)
        ):
            raise HTTPException(status_code=400, detail="Current password is incorrect.")
        user.hashed_password = get_password_hash(new_password)

    if full_name is not None:
        user.full_name = full_name.strip() or None

    await db.commit()


# ---------------------------------------------------------------------------
# Per-user UI preferences
# ---------------------------------------------------------------------------

_UI_PREF_KEYS = ("theme", "mode", "consumer_style")


async def get_ui_prefs(db: AsyncSession, user_id: str) -> dict:
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return dict(user.ui_prefs or {})


async def update_ui_prefs(db: AsyncSession, user_id: str, prefs: dict) -> dict:
    """Merge the provided keys into the user's stored UI preferences."""
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    merged = dict(user.ui_prefs or {})
    for key in _UI_PREF_KEYS:
        value = prefs.get(key)
        if isinstance(value, str) and value:
            merged[key] = value
    user.ui_prefs = merged
    await db.commit()
    return merged


async def rotate_api_key(db: AsyncSession, user_id: uuid.UUID) -> ApiKeyResponse:
    """Generate (or regenerate) the user's API key. Stores only the hash +
    display prefix and returns the raw key once — it can't be recovered later."""
    user = await _user_or_404(db, user_id)
    raw, hashed, prefix = generate_api_key()
    user.api_key_hash = hashed
    user.api_key_prefix = prefix
    await db.commit()
    return ApiKeyResponse(api_key=raw, api_key_prefix=prefix)


async def clear_api_key(db: AsyncSession, user_id: uuid.UUID) -> None:
    user = await _user_or_404(db, user_id)
    user.api_key_hash = None
    user.api_key_prefix = None
    await db.commit()


@lru_cache(maxsize=1)
def _load_ui_roles() -> list[dict]:
    path = Path(__file__).resolve().parents[4] / "config" / "ui_roles.json"
    return json.loads(path.read_text(encoding="utf-8")).get("roles", [])


def get_ui_role_for_clearance(clearance_level: int | None) -> dict:
    if clearance_level is None:
        raise HTTPException(status_code=403, detail="User has no clearance level")

    for role in _load_ui_roles():
        if role.get("clearance_level") == clearance_level:
            return role

    raise HTTPException(
        status_code=404,
        detail=f"No UI role configured for clearance level {clearance_level}",
    )


async def setup_root_user(
    db: AsyncSession, *, email: str, full_name: str | None, password: str,
) -> User:
    if await root_user_exists(db):
        raise HTTPException(status_code=403, detail="Root user already exists")

    email = _normalize_email(email)
    existing = await get_user_by_email(db, email)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Email already registered")

    admin_role = await get_role_by_name(db, "Admin")
    if admin_role is None:
        raise HTTPException(status_code=500, detail="Admin role not found — run db init first")

    admin_group = await get_group_by_name(db, "Administrators")
    if admin_group is None:
        admin_group = await create_group(
            db, name="Administrators", description="System Root Access",
        )
        await create_role_group(db, role_id=admin_role.id, group_id=admin_group.id)

    hashed_password = get_password_hash(password)
    user = User(
        email=email,
        full_name=full_name,
        hashed_password=hashed_password,
        is_root=True,
    )
    db.add(user)
    await db.flush()

    await create_user_group(db, user_id=user.id, group_id=admin_group.id)
    await db.commit()
    return user
