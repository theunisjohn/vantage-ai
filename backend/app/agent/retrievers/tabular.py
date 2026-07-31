"""Tabular retriever — exposes the typed-node KG as agent tools.

Two read-only tools per datasource, scoped to that datasource and limited to
the labels declared in the ingestion's ``tables`` mapping:

- ``tabular_lookup_node__<slug>``     — fetch a row by (label, primary-key value).
- ``tabular_node_neighbors__<slug>``  — one-hop traversal from a typed node.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger

from ...graph.neo4j_client import get_neo4j_client
from ...graph.tabular_consumer import _stringify_id, node_id_for
from ...graph.tabular_mapping import TableMapping, TableMappingError, parse_mapping
from ...orm.models.data import DataSource
from ...orm.models.ingestion import Ingestion
from ...orm.models.workspace import Workspace
from ...orm.repository import database as repo
from ...routers.v1.graph.service import build_access_context
from ..extract import ExtractedSignals
from ..retriever import Contribution, RetrievalContext, Retriever, resolve_param
from ..tool import FunctionTool, Tool, ToolContext
from .graph import _slug

logger = get_logger("TABULAR/RETRIEVAL")

_DEFAULT_MAX_ATTEMPTS = 8


class TabularRetriever(Retriever):
    kind = "tabular"

    async def contribute(
        self,
        db: AsyncSession,
        workspace: Workspace,
        data_source: DataSource,
        ingestion: Ingestion,
        user_query: str,
        ctx: RetrievalContext,
    ) -> Contribution:
        del workspace, user_query, ctx
        ingestion_config = await repo.get_latest_ingestion_config_dict(db, ingestion.id)
        try:
            mapping = parse_mapping(ingestion_config.get("tables"))
        except TableMappingError as exc:
            logger.log(
                f"tabular ingestion {ingestion.id} has invalid mapping: {exc}"
            )
            return Contribution()
        labels = sorted({spec.label for spec in mapping.tables.values()})
        if not labels:
            return Contribution()
        return Contribution(tools=_build_tabular_tools(data_source, mapping))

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
        del workspace, user_query
        ingestion_config = await repo.get_latest_ingestion_config_dict(db, ingestion.id)
        try:
            mapping = parse_mapping(ingestion_config.get("tables"))
        except TableMappingError:
            return Contribution()
        labels = sorted({spec.label for spec in mapping.tables.values()})
        if not labels:
            return Contribution()

        max_attempts = int(resolve_param(
            ctx, self.kind, data_source.config or {},
            "max_attempts", _DEFAULT_MAX_ATTEMPTS,
        ))
        candidates = _candidate_pk_pairs(signals, labels, max_attempts)

        access = await build_access_context(db, ctx.current_user)
        client = await get_neo4j_client()

        rows: list[tuple[str, dict]] = []
        # node_id -> (label, neighbor_rows) for nodes we'll expand one hop on.
        # Keyed by id so a node matched via two different fallbacks (PK and
        # property) doesn't get expanded twice.
        expansions: dict[str, tuple[str, list[dict]]] = {}
        trace_hits: list[dict] = []

        # Pass 1 — PK lookup. The user might have typed the literal id; cheap
        # to try first because it's a single get_typed_node per candidate.
        seen_ids: set[str] = set()
        for label, pk_value in candidates:
            normalized = _stringify_id(pk_value)
            derived_id = node_id_for(label, normalized)
            try:
                node = await client.get_typed_node(
                    label=label,
                    node_id=derived_id,
                    access=access,
                    data_source_id=data_source.id,
                )
            except ValueError:
                continue
            if node is None:
                continue
            if derived_id in seen_ids:
                continue
            seen_ids.add(derived_id)
            rows.append((label, node))
            trace_hits.append({
                "label": label,
                "match": "pk",
                "pk_value": pk_value,
                "node_id": derived_id,
            })
            expansions[derived_id] = (label, [])

        # Pass 2 — property fallback. The workflow path can't ask the LLM to
        # pick the right tool, and "Alpha Retail" (a name) hashes to a
        # different id than "C1023" (the PK), so the PK pass misses every
        # name-style reference. Try each entity name as a value against the
        # known searchable columns of each spec. node_properties is the set
        # the consumer persists (consumer writes ALL non-PK columns when the
        # spec list is empty — that case is unreachable from here because
        # find_typed_nodes_by_property requires a column name, but the FK
        # columns and any explicit node_properties cover the common case).
        if signals.entity_names:
            specs_by_label: dict[str, list[Any]] = {}
            for spec in mapping.tables.values():
                specs_by_label.setdefault(spec.label, []).append(spec)
            for name in signals.entity_names:
                for label, specs in specs_by_label.items():
                    cols: list[str] = []
                    seen_cols: set[str] = set()
                    for spec in specs:
                        for col in spec.node_properties:
                            if col not in seen_cols:
                                seen_cols.add(col)
                                cols.append(col)
                        for fk in spec.foreign_keys:
                            if fk.column not in seen_cols:
                                seen_cols.add(fk.column)
                                cols.append(fk.column)
                    for col in cols:
                        try:
                            matches = await client.find_typed_nodes_by_property(
                                label=label,
                                property_name=col,
                                value=name,
                                access=access,
                                data_source_id=data_source.id,
                                limit=3,
                            )
                        except ValueError:
                            continue
                        for node in matches:
                            node_id = str(node.get("id") or "")
                            if not node_id or node_id in seen_ids:
                                continue
                            seen_ids.add(node_id)
                            rows.append((label, node))
                            trace_hits.append({
                                "label": label,
                                "match": "property",
                                "property": col,
                                "value": name,
                                "node_id": node_id,
                            })
                            expansions[node_id] = (label, [])

        # Pass 3 — one-hop expansion of every matched node. Gives synthesis
        # the linked rows (e.g. matched Customer 'Alpha Retail' → its
        # PLACED_BY Orders) so the workflow path can answer relationship
        # questions in one shot instead of saying "I don't know".
        for node_id, (label, _) in list(expansions.items()):
            try:
                neighbors = await client.neighbors_typed(
                    label=label,
                    node_id=node_id,
                    access=access,
                    data_source_id=data_source.id,
                )
            except ValueError:
                neighbors = []
            expansions[node_id] = (label, neighbors)

        if not rows:
            return Contribution(retrieval_mode="tabular")
        return Contribution(
            context_block=(
                f"## Tabular context from '{data_source.name}'\n\n"
                + _format_tabular_rows_with_neighbors(rows, expansions)
            ),
            trace={"tabular": trace_hits},
            retrieval_mode="tabular",
        )


def _candidate_pk_pairs(
    signals: ExtractedSignals, labels: list[str], cap: int,
) -> list[tuple[str, str]]:
    """Build candidate ``(label, pk_value)`` pairs to try.

    Direct regex hits first (highest signal), then the cross-product of
    extracted entity names with each declared label.
    """
    out: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for label, pk_value in signals.pk_hits:
        if label not in labels:
            continue
        key = (label, pk_value)
        if key in seen:
            continue
        seen.add(key)
        out.append(key)
        if len(out) >= cap:
            return out

    for name in signals.entity_names:
        for label in labels:
            key = (label, name)
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
            if len(out) >= cap:
                return out
    return out


def _format_tabular_rows(rows: list[tuple[str, dict]]) -> str:
    blocks: list[str] = []
    for label, node in rows:
        props = {
            k: v for k, v in node.items()
            if k not in {"labels", "data_source_id", "classification", "created_at"}
        }
        lines = [f"### {label} (id={node.get('id')})"]
        for k, v in props.items():
            lines.append(f"  - {k}: {v}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


_INTERNAL_KEYS = {"labels", "data_source_id", "classification", "created_at"}


def _format_tabular_rows_with_neighbors(
    rows: list[tuple[str, dict]],
    expansions: dict[str, tuple[str, list[dict]]],
) -> str:
    """Same as _format_tabular_rows but appends a one-hop neighbor section per
    matched node. Synthesis on the workflow path can then answer "what's
    related to X" without an extra retriever roundtrip."""
    blocks: list[str] = []
    for label, node in rows:
        node_id = str(node.get("id") or "")
        props = {k: v for k, v in node.items() if k not in _INTERNAL_KEYS}
        lines = [f"### {label} (id={node_id})"]
        for k, v in props.items():
            lines.append(f"  - {k}: {v}")
        _label, neighbors = expansions.get(node_id, (label, []))
        if neighbors:
            lines.append("  related:")
            for r in neighbors[:10]:
                direction = r.get("direction") or "OUT"
                predicate = r.get("predicate") or ""
                head = r.get("head") or {}
                tail = r.get("tail") or {}
                tail_labels = r.get("tail_labels") or tail.get("labels") or []
                tail_label = tail_labels[0] if tail_labels else "?"
                if direction == "OUT":
                    other = tail
                    arrow = f"—[{predicate}]→ {tail_label}"
                else:
                    other = head
                    head_labels = head.get("labels") or [label]
                    arrow = f"←[{predicate}]— {head_labels[0]}"
                other_props = {
                    k: v for k, v in other.items() if k not in _INTERNAL_KEYS
                }
                summary = ", ".join(
                    f"{k}={v}" for k, v in list(other_props.items())[:6]
                )
                lines.append(f"    - {arrow} ({summary})")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _build_tabular_tools(data_source: DataSource, mapping: TableMapping) -> list[Tool]:
    ds_id = data_source.id
    ds_name = data_source.name
    slug = _slug(ds_name)
    labels: list[str] = sorted({spec.label for spec in mapping.tables.values()})
    labels_str = ", ".join(labels)
    # Build a per-label hint of searchable properties for the find tool's
    # description. We list whatever's declared in the mapping (PK + any
    # explicit node_properties + FK columns). When node_properties is empty
    # the consumer writes every non-PK column, so the on-disk node may have
    # more fields than we can name here — the description flags that.
    label_to_props: dict[str, list[str]] = {}
    label_to_pk: dict[str, str] = {}
    for spec in mapping.tables.values():
        label_to_pk[spec.label] = spec.primary_key
        cols: list[str] = [spec.primary_key]
        cols.extend(spec.node_properties)
        for fk in spec.foreign_keys:
            if fk.column not in cols:
                cols.append(fk.column)
        # Stable order, no dupes.
        seen: set[str] = set()
        ordered = [c for c in cols if not (c in seen or seen.add(c))]
        label_to_props[spec.label] = ordered
    searchable_hint = "; ".join(
        f"{label}: {', '.join(props)}" for label, props in sorted(label_to_props.items())
    )

    def _props_with_pk(
        label: str, node: dict[str, Any], pk_value: str | None,
    ) -> dict[str, Any]:
        """Strip internal keys from a node's property map, then splice the
        natural PK back in when we know it. The consumer encodes the PK into
        the node id (it isn't stored as a property), so the agent would
        otherwise lose the user-facing identifier. ``pk_value`` is only
        provided when the caller resolved this node by primary key —
        neighbor traversals can't recover it without extra round-trips."""
        out = {
            k: v for k, v in node.items()
            if k not in {"labels", "data_source_id", "classification", "created_at"}
        }
        pk_col = label_to_pk.get(label)
        if pk_col and pk_value and pk_col not in out:
            out[pk_col] = pk_value
        return out

    async def lookup_node(args: dict[str, Any], tctx: ToolContext) -> str:
        label = str(args.get("label") or "").strip()
        pk_value = str(args.get("pk_value") or "").strip()
        node_id_arg = str(args.get("node_id") or "").strip()
        if not label:
            return json.dumps({"error": "label is required"})
        if not pk_value and not node_id_arg:
            return json.dumps({"error": "either pk_value or node_id is required"})
        if label not in labels:
            return json.dumps({"error": f"unknown label '{label}'; available: {labels}"})
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        # node_id wins when both are present — the caller has explicitly
        # told us they have an already-derived id. Otherwise re-derive
        # from the natural primary-key value.
        if node_id_arg:
            derived_id = node_id_arg
        else:
            derived_id = node_id_for(label, _stringify_id(pk_value))
        try:
            node = await client.get_typed_node(
                label=label,
                node_id=derived_id,
                access=access,
                data_source_id=ds_id,
            )
        except ValueError as exc:
            return json.dumps({"error": str(exc)})
        if node is None:
            return json.dumps({
                "found": False,
                "label": label,
                "pk_value": pk_value or None,
                "node_id": node_id_arg or None,
            })
        return json.dumps({
            "found": True,
            "id": derived_id,
            "label": label,
            "labels": list(node.get("labels") or []),
            "properties": _props_with_pk(label, node, pk_value or None),
            "classification": node.get("classification") or "UNCLASSIFIED",
        })

    async def find_nodes(args: dict[str, Any], tctx: ToolContext) -> str:
        label = str(args.get("label") or "").strip()
        property_name = str(args.get("property") or "").strip()
        value = str(args.get("value") or "").strip()
        if not label or not property_name or not value:
            return json.dumps({"error": "label, property, and value are required"})
        if label not in labels:
            return json.dumps({"error": f"unknown label '{label}'; available: {labels}"})
        try:
            limit = int(args.get("limit") or 10)
        except (TypeError, ValueError):
            limit = 10
        limit = max(1, min(limit, 50))
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        # PK shortcut: the primary-key column isn't stored as a node property
        # (the consumer encodes it into the node id instead — see
        # _node_properties in graph/tabular_consumer.py). So a Cypher property
        # match on the PK column would always miss. When the agent asks for
        # the PK column, derive the id and use get_typed_node — same surface,
        # same result, no re-ingest needed.
        if property_name == label_to_pk.get(label):
            derived_id = node_id_for(label, _stringify_id(value))
            try:
                node = await client.get_typed_node(
                    label=label,
                    node_id=derived_id,
                    access=access,
                    data_source_id=ds_id,
                )
            except ValueError as exc:
                return json.dumps({"error": str(exc)})
            nodes = [node] if node is not None else []
        else:
            try:
                nodes = await client.find_typed_nodes_by_property(
                    label=label,
                    property_name=property_name,
                    value=value,
                    access=access,
                    data_source_id=ds_id,
                    limit=limit,
                )
            except ValueError as exc:
                return json.dumps({"error": str(exc)})
        # If this was a PK-shortcut query, the matched node's natural PK is
        # exactly the input value. Otherwise we can't infer it — leave it out.
        pk_for_echo = value if property_name == label_to_pk.get(label) else None
        return json.dumps({
            "label": label,
            "property": property_name,
            "value": value,
            "count": len(nodes),
            "nodes": [
                {
                    "id": node.get("id"),
                    "labels": list(node.get("labels") or []),
                    "properties": _props_with_pk(label, node, pk_for_echo),
                    "classification": node.get("classification") or "UNCLASSIFIED",
                }
                for node in nodes
            ],
        })

    async def node_neighbors(args: dict[str, Any], tctx: ToolContext) -> str:
        label = str(args.get("label") or "").strip()
        node_id = str(args.get("node_id") or "").strip()
        if not label or not node_id:
            return json.dumps({"error": "label and node_id are required"})
        if label not in labels:
            return json.dumps({"error": f"unknown label '{label}'; available: {labels}"})
        access = await build_access_context(tctx.db, tctx.current_user)
        client = await get_neo4j_client()
        try:
            rows = await client.neighbors_typed(
                label=label,
                node_id=node_id,
                access=access,
                data_source_id=ds_id,
            )
        except ValueError as exc:
            return json.dumps({"error": str(exc)})
        _INTERNAL = {"labels", "data_source_id", "classification", "created_at"}
        out: list[dict[str, Any]] = []
        for r in rows:
            head = r.get("head") or {}
            tail = r.get("tail") or {}
            edge_props = dict(r.get("edge_properties") or {})
            for k in ("data_source_id", "source_document_id", "classification", "created_at"):
                edge_props.pop(k, None)
            out.append({
                "direction": r.get("direction"),
                "predicate": r.get("predicate"),
                "head_id": head.get("id"),
                "head_labels": list(head.get("labels") or []),
                "head_properties": {
                    k: v for k, v in head.items() if k not in _INTERNAL
                },
                "tail_id": tail.get("id"),
                "tail_labels": list(r.get("tail_labels") or tail.get("labels") or []),
                "tail_properties": {
                    k: v for k, v in tail.items() if k not in _INTERNAL
                },
                "edge_properties": edge_props,
                "source_document_id": r.get("source_document_id"),
            })
        return json.dumps(out)

    return [
        FunctionTool(
            name=f"tabular_lookup_node__{slug}",
            description=(
                f"Look up a row in '{ds_name}' by table label, given EITHER its "
                f"primary-key value (e.g. 'C3099' for a Customer) OR an already-"
                f"derived node id (e.g. one returned by "
                f"tabular_find_nodes__{slug} or as head_id/tail_id from "
                f"tabular_node_neighbors__{slug}). Available tables: "
                f"{labels_str}. Returns the row's properties and its node id. "
                f"IMPORTANT: 'pk_value' is the natural primary-key code from the "
                f"source CSV (typically a short id like 'C1023' or 'O5003'), NOT "
                f"a human-readable name or description. If the user referenced "
                f"the row by name (e.g. 'Alpha Retail', 'Acme Corp'), do NOT "
                f"guess that as the pk_value — call tabular_find_nodes__{slug} "
                f"with property='name' (or the appropriate descriptive column) "
                f"first to resolve the row, then pass the returned node_id back "
                f"to this tool if needed."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "label": {
                        "type": "string",
                        "description": f"Table label. Must be one of: {labels_str}.",
                    },
                    "pk_value": {
                        "type": "string",
                        "description": (
                            "Primary-key value of the row to fetch (the natural "
                            "key from the source CSV — typically a compact code "
                            "like 'C1023', not a name). Use this only when you "
                            "have the literal PK string. If the user referenced "
                            "the row by name or description, use "
                            f"tabular_find_nodes__{slug} instead. Mutually "
                            "exclusive with node_id."
                        ),
                    },
                    "node_id": {
                        "type": "string",
                        "description": (
                            "Already-derived node id, as returned by "
                            "tabular_find_nodes / tabular_node_neighbors. Use "
                            "this when you have an id in hand. Mutually "
                            "exclusive with pk_value."
                        ),
                    },
                },
                "required": ["label"],
            },
            fn=lookup_node,
        ),
        FunctionTool(
            name=f"tabular_find_nodes__{slug}",
            description=(
                f"PREFERRED entry point for '{ds_name}' when the user referenced "
                f"a row by a human-readable value (name, description, status, "
                f"email, etc.) rather than a primary-key code. Finds rows by a "
                f"property value (case-insensitive exact match on a single "
                f"column). Works for any declared column INCLUDING the "
                f"primary-key column — passing the table's PK column to "
                f"'property' is the right way to look up a row by its natural "
                f"key (e.g. property='order_id', value='O5003'). "
                f"Searchable columns per label: {searchable_hint}. "
                f"Example: user asks about 'customer Alpha Retail' → call with "
                f"label='Customer', property='name', value='Alpha Retail'. "
                f"Returns up to {{limit}} matching nodes with their ids; pass "
                f"an id to tabular_node_neighbors__{slug} to traverse from it."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "label": {
                        "type": "string",
                        "description": f"Table label. Must be one of: {labels_str}.",
                    },
                    "property": {
                        "type": "string",
                        "description": (
                            "Column to match on (the node property name). "
                            f"Suggested columns per label: {searchable_hint}."
                        ),
                    },
                    "value": {
                        "type": "string",
                        "description": "Value to match. Comparison is case-insensitive exact.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max matches to return (1–50; default 10).",
                    },
                },
                "required": ["label", "property", "value"],
            },
            fn=find_nodes,
        ),
        FunctionTool(
            name=f"tabular_node_neighbors__{slug}",
            description=(
                f"Traverse one hop (foreign-key edges) from a row in '{ds_name}'. "
                f"Available tables: {labels_str}. Pass the label and node id "
                f"returned by tabular_lookup_node__{slug} or "
                f"tabular_find_nodes__{slug}. Each neighbor in the response "
                f"includes the head + tail node IDs AND their full property "
                f"maps (head_properties, tail_properties) — you don't need "
                f"to call tabular_lookup_node__{slug} again to read those rows."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "label": {
                        "type": "string",
                        "description": f"Table label of the source row. Must be one of: {labels_str}.",
                    },
                    "node_id": {
                        "type": "string",
                        "description": f"Node id from tabular_lookup_node__{slug}.",
                    },
                },
                "required": ["label", "node_id"],
            },
            fn=node_neighbors,
        ),
    ]
