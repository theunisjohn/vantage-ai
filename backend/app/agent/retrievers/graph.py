"""Graph retriever — exposes the entity KG (rag-extracted) as agent tools.

Three read-only tools per datasource, each scoped to that datasource's slice
of the KG:

- ``graph_lookup_entity__<slug>``        — find canonical entities by name.
- ``graph_entity_neighbors__<slug>``     — one-hop assertion traversal.
- ``graph_documents_for_entity__<slug>`` — reverse: docs mentioning an entity.

Tool names are slug-suffixed to avoid ``ToolRegistry`` duplicate-name errors
when a workspace has multiple graph-backed datasources.
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ...graph.neo4j_client import get_neo4j_client
from ...orm.models.data import DataSource
from ...orm.models.ingestion import Ingestion
from ...orm.models.workspace import Workspace
from ...routers.v1.graph.service import build_access_context
from ..extract import ExtractedSignals
from ..retriever import Contribution, RetrievalContext, Retriever, resolve_param
from ..tool import FunctionTool, Tool, ToolContext


_NAME_SANITIZE_RE = re.compile(r"[^a-zA-Z0-9_]+")
_DEFAULT_MAX_NAMES = 5
_DEFAULT_LOOKUP_LIMIT = 3
_DEFAULT_DOCS_LIMIT = 5
_DEFAULT_TYPE_LIST_LIMIT = 50


def _slug(name: str) -> str:
    s = _NAME_SANITIZE_RE.sub("_", name.strip().lower()).strip("_")
    return s or "ds"


class GraphRetriever(Retriever):
    kind = "graph"

    async def contribute(
        self,
        db: AsyncSession,
        workspace: Workspace,
        data_source: DataSource,
        ingestion: Ingestion,
        user_query: str,
        ctx: RetrievalContext,
    ) -> Contribution:
        del db, workspace, ingestion, user_query
        src_cfg = data_source.config or {}
        lookup_limit = int(
            resolve_param(ctx, self.kind, src_cfg, "lookup_limit", _DEFAULT_LOOKUP_LIMIT)
        )
        docs_limit = int(
            resolve_param(ctx, self.kind, src_cfg, "docs_limit", _DEFAULT_DOCS_LIMIT)
        )
        return Contribution(
            tools=_build_graph_tools(data_source, lookup_limit, docs_limit),
        )

    async def direct_query(
        self,
        db: AsyncSession,
        workspace: Workspace,
        data_source: DataSource,
        ingestion: Ingestion,
        user_query: str,
        signals: ExtractedSignals,
        ctx: RetrievalContext,
    ) -> Contribution:
        del workspace, ingestion, user_query
        if not signals.entity_names and not signals.entity_types:
            return Contribution(retrieval_mode="graph")
        src_cfg = data_source.config or {}
        max_names = int(
            resolve_param(ctx, self.kind, src_cfg, "max_names", _DEFAULT_MAX_NAMES)
        )
        lookup_limit = int(
            resolve_param(ctx, self.kind, src_cfg, "lookup_limit", _DEFAULT_LOOKUP_LIMIT)
        )
        docs_limit = int(
            resolve_param(ctx, self.kind, src_cfg, "docs_limit", _DEFAULT_DOCS_LIMIT)
        )
        access = await build_access_context(db, ctx.current_user)
        client = await get_neo4j_client()

        blocks: list[str] = []
        trace_hits: list[dict] = []

        # Enumeration: "show all suppliers / customers" — list entities of each
        # type the query referenced. Name-lookup below handles specific names.
        for etype in signals.entity_types:
            listed = await client.list_entities_by_type(
                entity_type=etype, data_source_id=data_source.id, access=access,
                limit=_DEFAULT_TYPE_LIST_LIMIT,
            )
            if listed:
                names = ", ".join(e.get("canonical_name") or "?" for e in listed)
                blocks.append(f"### {etype} entities ({len(listed)})\n{names}")
                trace_hits.append({"entity_type": etype, "count": len(listed)})

        for name in signals.entity_names[:max_names]:
            ents = await client.lookup_entities_for_data_source(
                name=name, data_source_id=data_source.id, access=access,
                limit=lookup_limit,
            )
            for e in ents:
                cid = str(e.get("canonical_id") or "")
                if not cid:
                    continue
                neighbors = await client.neighbors(
                    cid, access=access, data_source_id=data_source.id,
                )
                docs = await client.documents_for_entity(
                    canonical_id=cid, data_source_id=data_source.id,
                    access=access, limit=docs_limit,
                )
                blocks.append(_format_entity_block(e, neighbors, docs))
                trace_hits.append({
                    "canonical_id": cid,
                    "canonical_name": e.get("canonical_name"),
                    "type": e.get("type"),
                    "neighbors": len(neighbors),
                    "documents": len(docs),
                })

        if not blocks:
            return Contribution(
                trace={"graph": trace_hits} if trace_hits else {},
                retrieval_mode="graph",
            )
        return Contribution(
            context_block=(
                f"## Graph context from '{data_source.name}'\n\n"
                + "\n\n".join(blocks)
            ),
            trace={"graph": trace_hits},
            retrieval_mode="graph",
        )


def _format_entity_block(
    entity: dict, neighbors: list[dict], docs: list[dict],
) -> str:
    canonical_name = entity.get("canonical_name") or "?"
    etype = entity.get("type") or "Entity"
    aliases = ", ".join(entity.get("aliases") or [])
    lines = [f"### {canonical_name} ({etype})"]
    if aliases:
        lines.append(f"aliases: {aliases}")
    if neighbors:
        lines.append("relationships:")
        for n in neighbors[:10]:
            head = (n.get("head") or {}).get("canonical_name") or "?"
            tail = (n.get("tail") or {}).get("canonical_name") or "?"
            pred = n.get("predicate") or ""
            direction = n.get("direction") or "OUT"
            if direction == "OUT":
                lines.append(f"  - {head} —[{pred}]→ {tail}")
            else:
                lines.append(f"  - {tail} —[{pred}]→ {head}")
    if docs:
        lines.append("mentioned in:")
        for d in docs:
            lines.append(f"  - {d.get('source_uri')} (confidence={d.get('confidence')})")
    return "\n".join(lines)


def _build_graph_tools(
    data_source: DataSource,
    lookup_limit: int = _DEFAULT_LOOKUP_LIMIT,
    docs_limit: int = _DEFAULT_DOCS_LIMIT,
) -> list[Tool]:
    ds_id = data_source.id
    ds_name = data_source.name
    slug = _slug(ds_name)

    async def lookup_entity(args: dict[str, Any], tctx: ToolContext) -> str:
        name = str(args.get("name") or "").strip()
        if not name:
            return json.dumps({"error": "name is required"})
        limit = int(args.get("limit") or lookup_limit)
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        rows = await client.lookup_entities_for_data_source(
            name=name, data_source_id=ds_id, access=access, limit=limit,
        )
        return json.dumps([
            {
                "canonical_id": r.get("canonical_id"),
                "canonical_name": r.get("canonical_name"),
                "type": r.get("type"),
                "aliases": list(r.get("aliases") or []),
            }
            for r in rows
        ])

    async def entity_neighbors(args: dict[str, Any], tctx: ToolContext) -> str:
        canonical_id = str(args.get("canonical_id") or "").strip()
        if not canonical_id:
            return json.dumps({"error": "canonical_id is required"})
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        rows = await client.neighbors(
            canonical_id, access=access, data_source_id=ds_id,
        )
        out: list[dict[str, Any]] = []
        for r in rows:
            head = r.get("head") or {}
            tail = r.get("tail") or {}
            out.append({
                "direction": r.get("direction"),
                "predicate": r.get("predicate"),
                "head": {
                    "canonical_id": head.get("id"),
                    "canonical_name": head.get("canonical_name"),
                    "type": head.get("type"),
                },
                "tail": {
                    "canonical_id": tail.get("id"),
                    "canonical_name": tail.get("canonical_name"),
                    "type": tail.get("type"),
                },
                "confidence": r.get("confidence"),
                "source_document_id": r.get("source_document_id"),
            })
        return json.dumps(out)

    async def documents_for_entity(args: dict[str, Any], tctx: ToolContext) -> str:
        canonical_id = str(args.get("canonical_id") or "").strip()
        if not canonical_id:
            return json.dumps({"error": "canonical_id is required"})
        limit = int(args.get("limit") or docs_limit)
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        rows = await client.documents_for_entity(
            canonical_id=canonical_id,
            data_source_id=ds_id,
            access=access,
            limit=limit,
        )
        return json.dumps([
            {
                "document_id": r.get("document_id"),
                "source_uri": r.get("source_uri"),
                "confidence": r.get("confidence"),
            }
            for r in rows
        ])

    async def list_entity_types(args: dict[str, Any], tctx: ToolContext) -> str:
        del args
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        rows = await client.list_entity_types_for_data_source(
            data_source_id=ds_id, access=access,
        )
        return json.dumps([
            {"type": r.get("type"), "count": r.get("count")} for r in rows
        ])

    async def list_entities(args: dict[str, Any], tctx: ToolContext) -> str:
        etype = str(args.get("type") or "").strip()
        if not etype:
            return json.dumps({"error": "type is required"})
        limit = int(args.get("limit") or 50)
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        rows = await client.list_entities_by_type(
            entity_type=etype, data_source_id=ds_id, access=access, limit=limit,
        )
        return json.dumps([
            {
                "canonical_id": r.get("canonical_id"),
                "canonical_name": r.get("canonical_name"),
                "type": r.get("type"),
                "aliases": list(r.get("aliases") or []),
            }
            for r in rows
        ])

    return [
        FunctionTool(
            name=f"graph_lookup_entity__{slug}",
            description=(
                f"Look up entities (people, organisations, products, places) "
                f"extracted from '{ds_name}' by name fragment (case-insensitive, "
                f"matches canonical name or any alias). Returns canonical_id "
                f"values to use with the other graph_*__{slug} tools."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name or alias fragment to search for."},
                    "limit": {"type": "integer", "description": "Maximum entities to return.", "default": lookup_limit},
                },
                "required": ["name"],
            },
            fn=lookup_entity,
        ),
        FunctionTool(
            name=f"graph_entity_neighbors__{slug}",
            description=(
                f"Given an entity canonical_id from '{ds_name}', return outgoing "
                f"and incoming assertions (relationships) extracted from that "
                f"datasource. Use to answer 'how is X related to Y' or "
                f"'what does X have / own / work for'."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "canonical_id": {
                        "type": "string",
                        "description": f"Entity canonical_id from graph_lookup_entity__{slug}.",
                    },
                },
                "required": ["canonical_id"],
            },
            fn=entity_neighbors,
        ),
        FunctionTool(
            name=f"graph_documents_for_entity__{slug}",
            description=(
                f"Given an entity canonical_id, return documents in '{ds_name}' "
                f"that mention it. Use to ground claims or fetch source documents."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "canonical_id": {
                        "type": "string",
                        "description": f"Entity canonical_id from graph_lookup_entity__{slug}.",
                    },
                    "limit": {"type": "integer", "description": "Maximum documents to return.", "default": docs_limit},
                },
                "required": ["canonical_id"],
            },
            fn=documents_for_entity,
        ),
        FunctionTool(
            name=f"graph_list_entity_types__{slug}",
            description=(
                f"List the distinct entity types present in '{ds_name}' (e.g. "
                f"CUSTOMER, SUPPLIER) with a count of each. Use this first when "
                f"the user asks what kinds of things exist, or to discover the "
                f"valid type to pass to graph_list_entities__{slug}."
            ),
            parameters={"type": "object", "properties": {}},
            fn=list_entity_types,
        ),
        FunctionTool(
            name=f"graph_list_entities__{slug}",
            description=(
                f"List all entities of a given type from '{ds_name}' — answers "
                f"'show all suppliers', 'which customers do we have', etc. The "
                f"'type' must be one of the types from graph_list_entity_types__"
                f"{slug} (e.g. SUPPLIER, CUSTOMER). Use this for enumeration; use "
                f"graph_lookup_entity__{slug} when you already know an entity's name."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "description": "Entity type to list, e.g. SUPPLIER or CUSTOMER.",
                    },
                    "limit": {"type": "integer", "description": "Maximum entities to return.", "default": 50},
                },
                "required": ["type"],
            },
            fn=list_entities,
        ),
    ]
