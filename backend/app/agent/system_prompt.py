"""Workspace static system prompt assembly.

Lives in its own module so both thread creation (`service.create_thread`) and
the agent loop (`runner.run_agent`) can build it without cross-importing.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..orm.repository import database as repo


async def assemble_workspace_system_prompt(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> str:
    prompts = await repo.list_system_prompts_for_workspace(db, workspace_id)
    return "\n\n".join(p.prompt_text for p in prompts)
