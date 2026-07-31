"""Remote MCP skill: turn an MCP server into a set of agent tools.

Generic across vendors — the skill config carries the minimal set the MCP
SDK needs to open a session (URL, transport, optional bearer auth). Tool
discovery is **explicit**: the UI calls ``discover_mcp_tools`` via a
dedicated endpoint, and the user saves the resulting tool list as part of
the skill config (``_discovered_tools`` cache + the editable
``tool_allowlist`` field). The save path never opens a network session —
keeps saves cheap and lets the user iterate on config without re-paying
the handshake cost.

Why per-call sessions for invocation: the chat path is request-scoped,
not background, so holding an MCP session open across requests would
tangle the FastAPI worker lifecycle. mem0 and other cloud MCPs handle a
fresh handshake per call fine at the latency budgets the agent already
tolerates.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from ...core.logger import get_logger
from ...orm.models.workspace import Skill
from ..tool import FunctionTool, Tool, ToolContext

logger = get_logger("AGENT/SKILL/MCP")

# Server-name uses '_' separators (LLM-tool-name safe) so the prefix we glue
# in front of every discovered tool is also clean.
_SLUG_RE = re.compile(r"[^a-zA-Z0-9_]+")

_DEFAULT_TIMEOUT_SECONDS = 30
_MAX_TIMEOUT_SECONDS = 120


def _slug(name: str) -> str:
    out = _SLUG_RE.sub("_", (name or "mcp").strip().lower()).strip("_")
    return out or "mcp"


def _coerce_int(value: Any, *, default: int, minimum: int, maximum: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, n))


def _build_headers(config: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    scheme = str(config.get("auth_scheme") or "bearer").lower()
    api_key = str(config.get("api_key") or "").strip()
    if scheme == "bearer" and api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _parse_allowlist(raw: Any) -> set[str] | None:
    """``None`` means 'allow all'; an empty set means 'allow nothing' (which
    surfaces as zero tools, intentional)."""
    if raw is None:
        return None
    if isinstance(raw, str):
        items = [s.strip() for s in raw.split(",") if s.strip()]
    elif isinstance(raw, list):
        items = [str(s).strip() for s in raw if str(s).strip()]
    else:
        return None
    if not items:
        return None
    return set(items)


# ---------------------------------------------------------------------------
# Session helper — used by both discovery and invocation
# ---------------------------------------------------------------------------


class _MCPSession:
    """Async-context-manager wrapper that picks the right transport based on
    ``config['transport']`` and yields a ready-to-use ``ClientSession``.

    Importing the MCP SDK inside the helper keeps the rest of the backend
    bootable when the optional dependency is missing — only MCP skills
    actually pay the import cost.
    """

    def __init__(self, config: dict[str, Any]) -> None:
        self._config = config
        self._cm = None
        self._session_cm = None
        self._session = None

    async def __aenter__(self):
        url = str(self._config.get("server_url") or "").strip()
        if not url:
            raise ValueError("MCP server_url is not configured")
        transport = str(self._config.get("transport") or "streamable_http").lower()
        headers = _build_headers(self._config)

        # Late import — keeps `mcp` an optional runtime dep for installs that
        # never create an MCP skill.
        from mcp import ClientSession

        if transport == "sse":
            from mcp.client.sse import sse_client
            self._cm = sse_client(url, headers=headers or None)
        else:
            # Default to the modern transport.
            from mcp.client.streamable_http import streamablehttp_client
            self._cm = streamablehttp_client(url, headers=headers or None)

        streams = await self._cm.__aenter__()
        # Both transports yield (read, write) or (read, write, *extra)
        # — only the first two are needed for ClientSession.
        read_stream, write_stream = streams[0], streams[1]
        self._session_cm = ClientSession(read_stream, write_stream)
        self._session = await self._session_cm.__aenter__()
        await self._session.initialize()
        return self._session

    async def __aexit__(self, exc_type, exc, tb):
        try:
            if self._session_cm is not None:
                await self._session_cm.__aexit__(exc_type, exc, tb)
        finally:
            if self._cm is not None:
                await self._cm.__aexit__(exc_type, exc, tb)


# ---------------------------------------------------------------------------
# Discovery (run on create_skill / update_skill)
# ---------------------------------------------------------------------------


async def discover_mcp_tools(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Open a short-lived MCP session, list_tools, and return JSON-friendly
    descriptors. Caller persists the result into
    ``skill.config['_discovered_tools']`` so the per-turn agent runtime can
    register tools without doing I/O."""
    timeout = _coerce_int(
        config.get("request_timeout_seconds"),
        default=_DEFAULT_TIMEOUT_SECONDS,
        minimum=1,
        maximum=_MAX_TIMEOUT_SECONDS,
    )

    async def _do() -> list[dict[str, Any]]:
        async with _MCPSession(config) as session:
            listing = await session.list_tools()
            tools: list[dict[str, Any]] = []
            for t in listing.tools or []:
                # ``inputSchema`` is camelCase on the wire; downstream we
                # mirror it to ``input_schema`` for tool-registration
                # convenience.
                schema = getattr(t, "inputSchema", None) or {
                    "type": "object",
                    "properties": {},
                }
                tools.append({
                    "name": t.name,
                    "description": getattr(t, "description", None) or "",
                    "input_schema": schema,
                })
            return tools

    return await asyncio.wait_for(_do(), timeout=timeout)


# ---------------------------------------------------------------------------
# Per-turn builder — pure, no I/O. Reads cached discovery off skill.config.
# ---------------------------------------------------------------------------


def build_mcp_skill_tools(skill: Skill) -> list[Tool]:
    config = dict(skill.config or {})
    discovered = config.get("_discovered_tools") or []
    if not isinstance(discovered, list) or not discovered:
        # No cached schemas — likely created before the discovery step
        # existed, or discovery failed. Don't expose anything; the user can
        # re-save the skill to refresh the cache.
        logger.log(
            f"MCP skill {skill.id} has no cached tools; "
            "re-save the skill to refresh.",
        )
        return []

    # Auto-derived from skill name — keeps two MCP skills in one workspace
    # from colliding in the per-turn ToolRegistry. No user knob: if you
    # rename the skill, the exposed tool names follow.
    prefix = _slug(skill.name or "mcp")
    allowlist = _parse_allowlist(config.get("tool_allowlist"))
    timeout = _coerce_int(
        config.get("request_timeout_seconds"),
        default=_DEFAULT_TIMEOUT_SECONDS,
        minimum=1,
        maximum=_MAX_TIMEOUT_SECONDS,
    )

    tools: list[Tool] = []
    for entry in discovered:
        if not isinstance(entry, dict):
            continue
        original_name = str(entry.get("name") or "").strip()
        if not original_name:
            continue
        if allowlist is not None and original_name not in allowlist:
            continue
        description = str(entry.get("description") or "").strip() or (
            f"MCP tool '{original_name}' from skill '{skill.name}'."
        )
        parameters = entry.get("input_schema") or {
            "type": "object",
            "properties": {},
        }
        exposed_name = _slug(f"{prefix}_{original_name}")

        # Capture per-tool state for the closure.
        tools.append(_build_tool(
            exposed_name=exposed_name,
            original_name=original_name,
            description=description,
            parameters=parameters,
            mcp_config=config,
            timeout=timeout,
        ))
    return tools


def _build_tool(
    *,
    exposed_name: str,
    original_name: str,
    description: str,
    parameters: dict[str, Any],
    mcp_config: dict[str, Any],
    timeout: int,
) -> FunctionTool:
    async def invoke(args: dict[str, Any], ctx: ToolContext) -> str:
        async def _call() -> str:
            async with _MCPSession(mcp_config) as session:
                result = await session.call_tool(original_name, args or {})
                return _stringify_result(result)
        try:
            return await asyncio.wait_for(_call(), timeout=timeout)
        except asyncio.TimeoutError:
            return json.dumps({
                "error": f"MCP tool '{original_name}' timed out after {timeout}s",
            })
        except Exception as exc:  # noqa: BLE001
            return json.dumps({
                "error": f"{type(exc).__name__}: {exc}",
                "tool": original_name,
            })

    return FunctionTool(
        name=exposed_name,
        description=description,
        parameters=parameters,
        fn=invoke,
    )


def _stringify_result(result: Any) -> str:
    """Coerce the MCP CallToolResult into a string the LLM can read.

    Prefers text content blocks; falls back to a JSON dump of the structured
    payload. If the server flagged an error we surface it as a JSON error so
    the runner's tool-error path matches the SQL/data-source convention.
    """
    is_error = bool(getattr(result, "isError", False))
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        # The SDK exposes typed blocks (TextContent, ImageContent, …) with
        # ``.text`` on text blocks. We surface text and stringify the rest.
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
            continue
        try:
            parts.append(json.dumps(_jsonable(block), default=str))
        except Exception:  # noqa: BLE001
            parts.append(str(block))
    body = "\n".join(p for p in parts if p)
    if is_error:
        return json.dumps({"error": body or "MCP tool reported an error"})
    structured = getattr(result, "structuredContent", None)
    if not body and structured is not None:
        return json.dumps(_jsonable(structured), default=str)
    return body or json.dumps({"result": None})


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        try:
            return value.model_dump()
        except Exception:  # noqa: BLE001
            pass
    if hasattr(value, "__dict__"):
        return {k: v for k, v in value.__dict__.items() if not k.startswith("_")}
    return value
