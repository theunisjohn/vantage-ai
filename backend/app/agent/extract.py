"""Query-time signal extraction for the workflow path.

One LLM-backed NER pass + a local regex/heuristic pass produce
:class:`ExtractedSignals`, consumed by per-retriever ``direct_query``.

The NER step uses a *query-specific* prompt
(:func:`app.graph.prompts.build_query_ner_prompt`), NOT the passage-oriented
ingestion extractor — the latter returns nothing for question-shaped input
like "find anything on Zenith Supplies" because the entity is asked about,
not described.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.core.logger import get_logger

from ..graph.prompts import build_query_ner_prompt
from ..llm.base import LLMClient, LLMProviderError

logger = get_logger("AGENT/EXTRACT")

_QUERY_NER_TIMEOUT_SECONDS = 15.0


_DEFAULT_ENTITY_TYPES = ["PERSON", "ORGANIZATION", "PRODUCT", "LOCATION"]


@dataclass
class ExtractedSignals:
    """Per-query signals shared across workflow retrievers."""

    entity_names: list[str] = field(default_factory=list)
    pk_hits: list[tuple[str, str]] = field(default_factory=list)
    # Entity *types* the query refers to (e.g. ['SUPPLIER']) — drives the
    # "list all suppliers" enumeration case that name-lookup can't serve.
    entity_types: list[str] = field(default_factory=list)


async def extract_query_signals(
    user_query: str,
    llm: LLMClient,
    workspace_config: dict[str, Any],
    *,
    known_labels: list[str] | None = None,
) -> ExtractedSignals:
    query = (user_query or "").strip()
    if not query:
        return ExtractedSignals()

    # Canonical location: workspace_config.retrieval.graph.query_ner_entity_types.
    # Fall back to the legacy top-level key for older workspaces.
    retrieval = workspace_config.get("retrieval") or {}
    graph_block = retrieval.get("graph") if isinstance(retrieval, dict) else None
    nested = (
        graph_block.get("query_ner_entity_types")
        if isinstance(graph_block, dict)
        else None
    )
    entity_types = list(
        nested
        or workspace_config.get("query_ner_entity_types")
        or _DEFAULT_ENTITY_TYPES
    )

    entity_names = await _query_ner(query, llm, entity_types)
    detected_types = _detect_entity_types(query, entity_types)
    pk_hits = _extract_pk_hits(query, known_labels or [])
    return ExtractedSignals(
        entity_names=entity_names, pk_hits=pk_hits, entity_types=detected_types,
    )


def _detect_entity_types(query: str, entity_types: list[str]) -> list[str]:
    """Detect which configured entity types the query refers to, so the graph
    retriever can enumerate them ('show all suppliers'). Matches the type word
    and a naive plural, case-insensitive, on word boundaries. Cheap, no LLM."""
    q = query.lower()
    out: list[str] = []
    seen: set[str] = set()
    for t in entity_types:
        base = t.strip().lower()
        if not base or base in seen:
            continue
        # Skip structural pseudo-types that aren't real-world things.
        if base in {"document", "entity", "mentioned_in"}:
            continue
        forms = {base, base + "s", base + "es"}
        if base.endswith("y"):
            forms.add(base[:-1] + "ies")
        if any(re.search(rf"\b{re.escape(f)}\b", q) for f in forms):
            seen.add(base)
            out.append(t.strip().upper())
    return out


async def _query_ner(
    query: str, llm: LLMClient, entity_types: list[str],
) -> list[str]:
    """Extract the named entities a user is asking about. Uses the
    query-specific prompt so question-shaped input still yields entities.
    Best-effort: any failure returns []."""
    system = build_query_ner_prompt(entity_types)
    try:
        resp = await asyncio.wait_for(
            llm.complete(messages=[{"role": "user", "content": query}], system=system),
            timeout=_QUERY_NER_TIMEOUT_SECONDS,
        )
    except (asyncio.TimeoutError, LLMProviderError) as exc:
        logger.log(f"query NER failed: {exc!r}")
        return []
    except Exception as exc:  # noqa: BLE001 — NER never blocks the path
        logger.log(f"query NER unexpected error: {exc!r}")
        return []

    names: list[str] = []
    seen: set[str] = set()
    for ent in _parse_entities(resp.content or ""):
        text = (ent.get("text") or "").strip()
        key = text.lower()
        if text and key not in seen:
            seen.add(key)
            names.append(text)
    return names


def _parse_entities(content: str) -> list[dict[str, Any]]:
    """Parse the {"entities": [...]} JSON, tolerating code fences / stray prose."""
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("```", 2)[1] if text.count("```") >= 2 else text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        logger.log(f"query NER: unparseable output {content[:160]!r}")
        return []
    ents = data.get("entities") if isinstance(data, dict) else None
    return [e for e in (ents or []) if isinstance(e, dict)]


# ---------------------------------------------------------------------------
# PK extraction (regex-only, no LLM call)
# ---------------------------------------------------------------------------

# Recognises: "<label> 12345", "<label> #INV-001", "<label> id: 7",
# "<label> id=7", "<label> number 42", optional surrounding quotes.
_PK_TEMPLATE = (
    r"\b{label}\b\s+(?:#|id\s*[:=]?\s*|number\s+)?[\"']?([A-Za-z0-9_\-]+)[\"']?"
)


def _extract_pk_hits(query: str, known_labels: list[str]) -> list[tuple[str, str]]:
    if not query or not known_labels:
        return []
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for label in known_labels:
        if not label:
            continue
        pattern = _PK_TEMPLATE.format(label=re.escape(label))
        for match in re.finditer(pattern, query, flags=re.IGNORECASE):
            value = match.group(1).strip()
            if not value:
                continue
            key = (label, value)
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
    return out
