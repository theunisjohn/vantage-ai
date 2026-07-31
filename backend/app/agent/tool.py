"""Agent tool interface.

A ``Tool`` is the thing the LLM can invoke. Data source adapters build tools
from workspace links; future skills will too. The agent runner owns a simple
registry keyed by tool name for a single run.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class ToolContext:
    db: AsyncSession
    workspace_id: uuid.UUID
    thread_id: uuid.UUID
    current_user: dict[str, Any]
    user_query: str | None = None
    llm_client: Any | None = None


class Tool(Protocol):
    name: str
    description: str
    parameters: dict[str, Any]

    async def invoke(self, args: dict[str, Any], ctx: ToolContext) -> str: ...


@dataclass
class FunctionTool:
    """Concrete :class:`Tool` built from a plain async function."""

    name: str
    description: str
    parameters: dict[str, Any]
    fn: Callable[[dict[str, Any], ToolContext], Awaitable[str]]

    async def invoke(self, args: dict[str, Any], ctx: ToolContext) -> str:
        return await self.fn(args, ctx)


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._by_name: dict[str, Tool] = {}
        for t in tools:
            if t.name in self._by_name:
                raise ValueError(f"Duplicate tool name: {t.name}")
            self._by_name[t.name] = t

    @property
    def tools(self) -> list[Tool]:
        return list(self._by_name.values())

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {"name": t.name, "description": t.description, "parameters": t.parameters}
            for t in self._by_name.values()
        ]

    def get(self, name: str) -> Tool | None:
        return self._by_name.get(name)
