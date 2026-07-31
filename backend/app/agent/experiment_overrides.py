"""Helpers for experiment trial overrides embedded in a workspace config.

Prompts (system/preamble/classifier) and skills are normally resolved from the
DB at runtime, NOT from ``workspace.config`` — so the experiment trial config
snapshot can't vary them through the plain config dict. To let trials sweep
those dimensions too, the orchestrator embeds an ``__experiment_overrides__``
block in the snapshot it injects as ``workspace_config_override``:

    config["__experiment_overrides__"] = {
        "system_prompt":     "...",          # replaces assembled workspace system prompt
        "preamble":          "...",          # replaces linked preamble prompts
        "classifier_prompt": "...",          # replaces linked classifier prompt
        "enabled_skill_ids": ["<uuid>", ...],# subset of workspace skills to keep
        "llm_provider_id":   "<uuid>",       # forces the completion LLM provider
    }

Each field is optional. When a key is absent the runtime falls back to the
normal DB resolution, so a trial only overrides what it explicitly sets. The
block is namespaced with a dunder key so it never collides with real config.
"""

from __future__ import annotations

import uuid
from typing import Any

OVERRIDE_KEY = "__experiment_overrides__"


def get_overrides(workspace_config: dict[str, Any] | None) -> dict[str, Any]:
    """Return the experiment-override block, or an empty dict."""
    if not workspace_config:
        return {}
    block = workspace_config.get(OVERRIDE_KEY)
    return block if isinstance(block, dict) else {}


def override_text(
    workspace_config: dict[str, Any] | None, field: str,
) -> str | None:
    """Return a prompt override string if present and non-empty, else None.

    ``None`` (key absent) means "fall back to DB". An explicitly empty string
    is treated as "no prompt" (intentionally blank), so callers can sweep the
    effect of removing a prompt entirely.
    """
    block = get_overrides(workspace_config)
    if field not in block:
        return None
    val = block.get(field)
    return str(val) if val is not None else ""


def has_override(workspace_config: dict[str, Any] | None, field: str) -> bool:
    return field in get_overrides(workspace_config)


def enabled_skill_ids(
    workspace_config: dict[str, Any] | None,
) -> set[str] | None:
    """Return the set of skill ids the trial keeps enabled, or None when the
    trial doesn't override skills (use all linked skills)."""
    block = get_overrides(workspace_config)
    if "enabled_skill_ids" not in block:
        return None
    ids = block.get("enabled_skill_ids") or []
    return {str(i) for i in ids}


def llm_provider_id(
    workspace_config: dict[str, Any] | None,
) -> uuid.UUID | None:
    """Return the LLM (completion) provider a trial forces, or None when the
    trial doesn't sweep the provider (fall back to the workspace default). Lets
    the provider itself be a variant dimension alongside prompts/skills/config.
    """
    block = get_overrides(workspace_config)
    raw = block.get("llm_provider_id")
    if not raw:
        return None
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError):
        return None


def scratch_collection_for_data_source(
    workspace_config: dict[str, Any] | None, data_source_id: str,
) -> str | None:
    """For ingestion variants (#2): the scratch collection id that retrieval
    should read from for this data source, instead of the live index. Returns
    None when this trial didn't re-ingest that data source. The map lives in
    ``__experiment_overrides__.rag_collection_by_ds = {data_source_id: coll_id}``.
    """
    block = get_overrides(workspace_config)
    mapping = block.get("rag_collection_by_ds")
    if not isinstance(mapping, dict):
        return None
    val = mapping.get(str(data_source_id))
    return str(val) if val else None
