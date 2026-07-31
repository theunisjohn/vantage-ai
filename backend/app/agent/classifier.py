"""Tiny LLM-backed classifier — one chat turn, one token out.

Routes the user's query between two execution paths:

- ``workflow`` — structured/repeatable lookup (fan out retrievers in parallel,
  one synthesis call).
- ``agent`` — ambiguous, exploratory, comparison, opinion (full tool-calling
  loop). Default fallback whenever classification fails.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger

from ..llm.base import LLMClient, LLMProviderError
from ..llm.factory import build_completion_client
from ..orm.models.workspace import Workspace
from ..orm.repository import database as repo
from . import experiment_overrides

logger = get_logger("AGENT/CLASSIFIER")


_DEFAULT_PROMPT = """You are a query router. Pick exactly one token:

- workflow — structured lookup of one or more named entities, records, or rows.
  Examples: "tell me about X", "show customer 123", "what orders did Y place",
  "look up product Z", "details on invoice INV-001".
- agent — anything requiring reasoning, comparison, opinion, summary - including summaries
  that look like sql tool invocations (list totels, aggregated, ...), or
  ambiguous intent. Examples: "what do you think of...", "compare A and B",
  "summarize the strategy", "should we...".

Respond with one word: "workflow" or "agent". No punctuation, no explanation."""



_TIMEOUT_SECONDS = 5.0


async def _resolve_classifier_prompt(
    db: AsyncSession, workspace: Workspace,
) -> str:
    """Return the workspace's first linked classifier-type prompt, or the
    hard-coded default. Extra classifier prompts are ignored with a log."""
    rows = await repo.list_classifier_prompts_for_workspace(db, workspace.id)
    if not rows:
        return _DEFAULT_PROMPT
    if len(rows) > 1:
        logger.log(
            f"classifier: {len(rows)} classifier prompts linked to workspace "
            f"{workspace.id}; using {rows[0].name!r}",
        )
    text = (rows[0].prompt_text or "").strip()
    return text or _DEFAULT_PROMPT


# Tool-producing skill kinds — when any of these are linked to a workspace,
# the classifier gets a per-turn suffix nudging it to pick "agent" so the
# tool actually fires (workflow path is tool-free by design).
_TOOL_SKILL_IDENTIFIERS = frozenset({"sql", "mcp", "web"})

# Hard cap on the per-turn suffix. Classifier runs on every turn within a
# 5-second timeout — we can't let a chatty MCP server with 30 advertised
# tools blow up the prompt or the latency budget.
_SKILLS_SUFFIX_MAX_CHARS = 600
_TOOL_DESC_MAX_CHARS = 140


def _first_sentence(text: str, *, max_chars: int = _TOOL_DESC_MAX_CHARS) -> str:
    """Trim a tool/skill description to a single short sentence for the
    classifier suffix. Cheap heuristic — split on the first sentence-ending
    punctuation, then char-cap. Empty input → empty string."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    for sep in (". ", "! ", "? ", "\n"):
        idx = cleaned.find(sep)
        if 0 < idx < max_chars:
            cleaned = cleaned[: idx + 1].rstrip()
            break
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


async def _skills_suffix(db: AsyncSession, workspace: Workspace) -> str:
    """Build the per-turn classifier suffix describing tool-capable skills
    linked to ``workspace``. Empty when none are linked — in that case the
    classifier sees exactly the unmodified prompt, so behavior matches the
    pre-change baseline.

    For MCP skills we surface the cached discovered-tool descriptions
    (written by ``app.agent.skills.mcp.discover_mcp_tools``). If that cache
    is empty (legacy skill row, or discovery failed at save time) we fall
    back to the skill's own ``description`` so the suffix still names the
    skill. Never raises — any failure here just returns ``""``.
    """
    try:
        skills = await repo.list_workspace_skills(db, workspace.id)
    except Exception as exc:  # noqa: BLE001
        logger.log(f"classifier: list_workspace_skills failed ({exc!r})")
        return ""

    lines: list[str] = []
    for skill in skills:
        if skill.identifier not in _TOOL_SKILL_IDENTIFIERS:
            continue
        name = (skill.name or skill.identifier).strip()
        if skill.identifier == "mcp":
            cached = (skill.config or {}).get("_discovered_tools") or []
            tool_bullets: list[str] = []
            if isinstance(cached, list):
                for entry in cached:
                    if not isinstance(entry, dict):
                        continue
                    tname = str(entry.get("name") or "").strip()
                    if not tname:
                        continue
                    tdesc = _first_sentence(entry.get("description") or "")
                    tool_bullets.append(
                        f"    * {tname}: {tdesc}" if tdesc else f"    * {tname}"
                    )
            if tool_bullets:
                lines.append(f'- mcp ("{name}"):')
                lines.extend(tool_bullets)
            else:
                fallback = _first_sentence(skill.description or "") or (
                    "remote MCP server (tool list not yet discovered)"
                )
                lines.append(f'- mcp ("{name}"): {fallback}')
        elif skill.identifier == "web":
            # Only the SearXNG adapter actually exposes a tool today; for any
            # other service_type the skill produces zero callable tools, so
            # we deliberately don't nudge the classifier toward agent for it.
            svc = str((skill.config or {}).get("service_type") or "").strip().lower()
            if svc != "searxng":
                continue
            desc = _first_sentence(skill.description or "") or (
                "live web search via a configured SearXNG instance"
            )
            lines.append(f'- web ("{name}"): {desc}')
        else:  # sql
            desc = _first_sentence(skill.description or "") or (
                "query a configured relational database"
            )
            lines.append(f'- sql ("{name}"): {desc}')

    if not lines:
        return ""

    header = (
        "The current workspace has these skills wired (route to \"agent\" "
        "when the user's query could plausibly use any of them):"
    )
    suffix = "\n\n" + header + "\n" + "\n".join(lines)
    if len(suffix) > _SKILLS_SUFFIX_MAX_CHARS:
        suffix = suffix[: _SKILLS_SUFFIX_MAX_CHARS - 1].rstrip() + "…"
    return suffix


async def classify_query(
    db: AsyncSession,
    *,
    workspace: Workspace,
    user_query: str,
    http_timeout: float,
    llm_client_override: LLMClient | None = None,
    workspace_config_override: dict | None = None,
) -> Literal["agent", "workflow"]:
    query = (user_query or "").strip()
    if not query:
        return "agent"

    client = llm_client_override or await _resolve_classifier_client(
        db, workspace, http_timeout=http_timeout,
    )
    if client is None:
        logger.log("classifier: no LLM client available; defaulting to agent")
        return "agent"

    # Experiment trials can override the router prompt via the injected config.
    override_prompt = experiment_overrides.override_text(
        workspace_config_override, "classifier_prompt",
    )
    if override_prompt:
        prompt = override_prompt
    else:
        prompt = await _resolve_classifier_prompt(db, workspace)
    # Per-turn nudge: if the workspace has tool-capable skills linked,
    # append a list of them so the classifier prefers "agent" when the
    # query could plausibly use one. Workflow path is tool-free by design,
    # so without this nudge a skill-flavored query routed to workflow
    # silently drops the tool call.
    skills_suffix = await _skills_suffix(db, workspace)
    system_prompt = prompt + skills_suffix if skills_suffix else prompt

    try:
        response = await asyncio.wait_for(
            client.complete(
                messages=[{"role": "user", "content": query}],
                system=system_prompt,
            ),
            timeout=_TIMEOUT_SECONDS,
        )
    except (asyncio.TimeoutError, LLMProviderError) as exc:
        logger.log(f"classifier: failed ({exc!r}); defaulting to agent")
        return "agent"
    except Exception as exc:  # noqa: BLE001
        logger.log(f"classifier: unexpected error ({exc!r}); defaulting to agent")
        return "agent"

    raw = (response.content or "").strip().lower()
    token = raw.split()[0] if raw else ""
    token = token.strip(".,!?\"'()[]{}")
    if token == "workflow":
        return "workflow"
    if token == "agent":
        return "agent"
    logger.log(f"classifier: unrecognized output {raw!r}; defaulting to agent")
    return "agent"


async def _resolve_classifier_client(
    db: AsyncSession, workspace: Workspace, *, http_timeout: float,
) -> LLMClient | None:
    cfg = await repo.get_latest_workspace_config_dict(db, workspace.id)
    override = cfg.get("query_classifier_provider_id")
    provider_id: uuid.UUID | None = None
    if override:
        try:
            provider_id = uuid.UUID(str(override))
        except (TypeError, ValueError):
            logger.log(f"classifier: invalid query_classifier_provider_id {override!r}")
            provider_id = None

    if provider_id is not None:
        link = await repo.get_workspace_llm_provider_link(db, workspace.id, provider_id)
        if link is not None:
            provider = await repo.get_llm_provider_by_id(db, provider_id)
            if provider is not None:
                try:
                    return build_completion_client(provider, timeout=http_timeout)
                except Exception as exc:  # noqa: BLE001
                    logger.log(f"classifier: build_completion_client failed: {exc!r}")

    # Fall back to workspace default LLM.
    link = await repo.get_default_workspace_llm_provider_link(db, workspace.id)
    if link is None:
        link = await repo.get_any_workspace_llm_provider_link(db, workspace.id)
    if link is None:
        return None
    provider = await repo.get_llm_provider_by_id(db, link.llm_provider_id)
    if provider is None:
        return None
    try:
        return build_completion_client(provider, timeout=http_timeout)
    except Exception as exc:  # noqa: BLE001
        logger.log(f"classifier: build_completion_client failed: {exc!r}")
        return None
