"""Resolution + gating helpers for the public /api/<slug> surface.

These sit in front of the existing chat services (run_thread_chat, create_thread)
so external API callers get the exact same agent runtime as the UI.
"""

import uuid

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ....orm.models.workspace import Workspace
from ....orm.repository import database as repo
from ..chat.service import _get_thread_or_404


async def resolve_published_api_workspace(db: AsyncSession, slug: str) -> Workspace:
    """Resolve an agent by slug for the public API and enforce the agent-side
    gate: it must exist, be published, and have the ``api_access`` config flag
    enabled. (The caller-side gate — valid key + allow_api — is enforced by the
    ``get_api_user`` dependency.)"""
    ws = await repo.get_workspace_by_slug(db, slug)
    if ws is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if ws.published_at is None:
        raise HTTPException(status_code=403, detail="This agent is not published.")
    cfg = await repo.get_latest_workspace_config_dict(db, ws.id)
    if not bool(cfg.get("api_access", False)):
        raise HTTPException(status_code=403, detail="API access is not enabled for this agent.")
    return ws


async def assert_thread_in_workspace(
    db: AsyncSession, thread_id: uuid.UUID, workspace_id: uuid.UUID,
) -> None:
    """Ensure a thread belongs to the slug-resolved workspace so a key scoped
    to one agent can't drive a thread created under another."""
    thread = await _get_thread_or_404(db, thread_id)
    if thread.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Thread not found")
