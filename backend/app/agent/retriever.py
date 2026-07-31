"""Ingestion-kind → retriever registry.

A retriever knows how to read from one ingestion kind's persisted index:

- ``rag``     → embed query, hit pgvector + BM25, return a context block.
- ``graph``   → expose Cypher-backed entity tools.
- ``tabular`` → expose typed-node lookup / neighbors tools.

The dispatch axis is ``Ingestion.kind``, not ``DataConnector.vendor``: once an
ingestion has run, retrieval hits the index the consumer wrote (pgvector or
Neo4j) regardless of where the bytes were originally fetched from.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, ClassVar

from sqlalchemy.ext.asyncio import AsyncSession

from ..orm.models.data import DataSource
from ..orm.models.ingestion import Ingestion
from ..orm.models.workspace import Workspace
from .tool import Tool

if TYPE_CHECKING:  # avoid runtime cycle: extract.py imports Retriever-friendly types
    from .extract import ExtractedSignals


@dataclass
class RetrievalContext:
    """Per-turn context handed to every retriever.

    ``overrides`` carries the resolved per-kind retrieval parameter block
    (e.g. ``{"rag": {"top_k": 5, "method": "hybrid"}, "graph": {...}}``).
    Retrievers should read tunables via :func:`resolve_param` rather than
    poking at ``workspace_config`` directly — that helper layers a per-source
    override on top of these per-kind defaults. MLflow experiments inject
    swept values into this dict at the start of a run.
    """

    current_user: dict[str, Any]
    http_timeout: float
    workspace_config: dict[str, Any]
    overrides: dict[str, dict[str, Any]] = field(default_factory=dict)


def resolve_param(
    ctx: "RetrievalContext",
    kind: str,
    source_config: dict[str, Any] | None,
    key: str,
    default: Any,
) -> Any:
    """Resolve a single retrieval parameter.

    Precedence depends on the per-source ``retrieval.override_agent`` flag:

    * **override_agent = True** — per-source values win:
      ``source_config["retrieval"][key]`` →
      ``ctx.overrides[kind][key]`` → ``default``.
    * **override_agent = False or missing** (default behaviour) — the
      workspace agent-builder values win:
      ``ctx.overrides[kind][key]`` →
      ``source_config["retrieval"][key]`` → ``default``.

    This matches operator intuition: the agent builder is the headline UI
    for retrieval tuning, so its settings should normally drive the loop;
    a data source may opt into being the authoritative source of truth
    by ticking the "Override agent settings" checkbox on its edit form.
    """
    src_retrieval = ((source_config or {}).get("retrieval") or {})
    kind_overrides = ctx.overrides.get(kind) or {}
    override_agent = bool(src_retrieval.get("override_agent"))

    if override_agent:
        if key in src_retrieval and src_retrieval[key] is not None:
            return src_retrieval[key]
        if key in kind_overrides and kind_overrides[key] is not None:
            return kind_overrides[key]
        return default

    if key in kind_overrides and kind_overrides[key] is not None:
        return kind_overrides[key]
    if key in src_retrieval and src_retrieval[key] is not None:
        return src_retrieval[key]
    return default


# Legacy flat keys on the workspace config that historically targeted the rag
# retriever. Lifted into overrides["rag"] so old workspaces keep working.
_LEGACY_RAG_KEY_MAP: dict[str, str] = {
    "retrieval_query_rewrite_enabled": "query_rewrite_enabled",
    "retrieval_query_expansion_count": "query_expansion_count",
    "retrieval_hyde_enabled": "hyde_enabled",
    "retrieval_rerank_top_n": "rerank_top_n",
}


def build_overrides_from_workspace_config(
    workspace_config: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    """Materialise the per-kind overrides dict from the latest workspace config.

    Reads the structured ``retrieval`` block (``{"rag": {...}, "graph": {...}}``)
    and, for backwards compatibility, lifts any legacy flat ``retrieval_*``
    keys into ``overrides["rag"]`` (the structured block always wins).
    """
    cfg = workspace_config or {}
    structured = (cfg.get("retrieval") or {})
    overrides: dict[str, dict[str, Any]] = {
        kind: dict(params) for kind, params in structured.items()
        if isinstance(params, dict)
    }
    rag = overrides.setdefault("rag", {})
    for legacy_key, new_key in _LEGACY_RAG_KEY_MAP.items():
        if new_key in rag:
            continue  # structured block wins
        if legacy_key in cfg and cfg[legacy_key] is not None:
            rag[new_key] = cfg[legacy_key]
    if not rag:
        overrides.pop("rag", None)
    return overrides


def active_retriever_kinds(workspace_config: dict[str, Any] | None) -> set[str]:
    """Set of ingestion kinds whose retriever should run this turn.

    The canvas writes a ``retrieval.<kind>`` block into ``workspace_config``
    only when a retriever node of that variant is wired to the agent. Block
    presence is therefore the activation signal: an ingestion whose
    ``kind`` has no matching block is inert, even if its data source is
    linked to the workspace.
    """
    retrieval = (workspace_config or {}).get("retrieval")
    if not isinstance(retrieval, dict):
        return set()
    return {
        kind for kind, params in retrieval.items()
        if isinstance(params, dict)
    }


@dataclass
class Contribution:
    """One retriever's per-ingestion output for the agent turn."""

    tools: list[Tool] = field(default_factory=list)
    context_block: str | None = None
    trace: dict[str, list[dict]] = field(default_factory=dict)
    retrieval_mode: str | None = None
    # The query as actually issued to retrieval after rewrite/expansion, when
    # it differs from the user's raw query. ``None`` means no enhancement ran
    # (or it produced nothing new). Surfaced up to the agent/workflow so the
    # enhanced query can be persisted on ThreadMessage.content_enhanced and
    # ThreadStats.user_query_enhanced.
    enhanced_query: str | None = None


class Retriever(ABC):
    """Per-ingestion-kind retriever.

    Two surfaces:
    - ``contribute`` (agent path) — may emit tools and/or a context block.
    - ``direct_query`` (workflow path) — produce a context block directly,
      using pre-extracted signals (entity names, table PKs). The default
      returns an empty :class:`Contribution` so retrievers without a
      workflow surface stay backward-compatible.
    """

    kind: ClassVar[str]

    @abstractmethod
    async def contribute(
        self,
        db: AsyncSession,
        workspace: Workspace,
        data_source: DataSource,
        ingestion: Ingestion,
        user_query: str,
        ctx: RetrievalContext,
    ) -> Contribution: ...

    async def direct_query(
        self,
        db: AsyncSession,
        workspace: Workspace,
        data_source: DataSource,
        ingestion: Ingestion,
        user_query: str,
        signals: "ExtractedSignals",
        ctx: RetrievalContext,
    ) -> Contribution:
        del db, workspace, data_source, ingestion, user_query, signals, ctx
        return Contribution()


_REGISTRY: dict[str, Callable[[], Retriever]] = {}


def register_retriever(kind: str, factory: Callable[[], Retriever]) -> None:
    _REGISTRY[kind] = factory


def get_retriever(kind: str) -> Retriever | None:
    factory = _REGISTRY.get(kind)
    return factory() if factory else None
