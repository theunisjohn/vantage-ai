"""Turn workspace-linked skills into agent-callable tools."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ...orm.repository import database as repo
from ..tool import Tool
from .mcp_client import build_mcp_skill_tools
from .sql import build_sql_skill_tools
from .web import build_web_skill_tools


async def build_workspace_skill_tools(
    db: AsyncSession,
    *,
    workspace_id,
    enabled_skill_ids: set[str] | None = None,
) -> list[Tool]:
    """Build agent tools for a workspace's linked skills.

    When ``enabled_skill_ids`` is provided (experiment trials), only skills
    whose id is in that set are included — letting a trial sweep skills on/off
    without changing the workspace links. ``None`` means "use all linked
    skills" (normal chat path).
    """
    tools: list[Tool] = []
    for skill in await repo.list_workspace_skills(db, workspace_id):
        if enabled_skill_ids is not None and str(skill.id) not in enabled_skill_ids:
            continue
        if skill.identifier == "sql":
            tools.extend(build_sql_skill_tools(skill))
        elif skill.identifier == "mcp":
            tools.extend(build_mcp_skill_tools(skill))
        elif skill.identifier == "web":
            tools.extend(build_web_skill_tools(skill))
    return tools
