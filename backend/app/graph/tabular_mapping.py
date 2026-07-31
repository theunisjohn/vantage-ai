"""Schema for the user-supplied table-to-graph mapping.

Lives on ``IngestionConfig.config["tables"]`` for ``kind="tabular"``. Each
entry describes how rows of one source file (or sheet) become nodes, and how
columns become edges to other tables.

Validation is strict: every label, edge name, and column reference is
checked against the declared mapping. Cypher labels and edge types are
derived from these strings, so anything unsanitized would be a Cypher
injection vector — keep the regex tight.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_LABEL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_EDGE_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")


class TableMappingError(ValueError):
    """Raised when the user-provided ``tables`` mapping is malformed."""


@dataclass(frozen=True)
class ForeignKey:
    column: str
    target: str
    edge: str
    direction: str  # "out" or "in"
    edge_properties: tuple[str, ...] = ()


@dataclass(frozen=True)
class TableSpec:
    file: str
    label: str
    primary_key: str
    node_properties: tuple[str, ...] = ()
    foreign_keys: tuple[ForeignKey, ...] = ()


@dataclass(frozen=True)
class TableMapping:
    tables: dict[str, TableSpec] = field(default_factory=dict)  # keyed by file basename

    def by_label(self, label: str) -> TableSpec | None:
        for spec in self.tables.values():
            if spec.label == label:
                return spec
        return None


def _validate_label(label: str) -> str:
    if not isinstance(label, str) or not _LABEL_RE.match(label):
        raise TableMappingError(
            f"Invalid label {label!r}: must match {_LABEL_RE.pattern}"
        )
    return label


def _validate_edge(edge: str) -> str:
    if not isinstance(edge, str) or not _EDGE_RE.match(edge):
        raise TableMappingError(
            f"Invalid edge name {edge!r}: must be UPPER_SNAKE_CASE matching {_EDGE_RE.pattern}"
        )
    return edge


def parse_mapping(raw: dict | None) -> TableMapping:
    if not isinstance(raw, dict) or not raw:
        raise TableMappingError(
            "config.tables is required for kind='tabular' and must be a non-empty object"
        )

    parsed: dict[str, TableSpec] = {}
    for file_key, entry in raw.items():
        if not isinstance(entry, dict):
            raise TableMappingError(f"tables[{file_key!r}] must be an object")
        label = _validate_label(str(entry.get("label", "")))
        pk = str(entry.get("primary_key", "")).strip()
        if not pk:
            raise TableMappingError(f"tables[{file_key!r}].primary_key is required")
        node_props = tuple(str(c) for c in (entry.get("node_properties") or []))

        fks_raw = entry.get("foreign_keys") or []
        if not isinstance(fks_raw, list):
            raise TableMappingError(f"tables[{file_key!r}].foreign_keys must be a list")
        fks: list[ForeignKey] = []
        for fk in fks_raw:
            if not isinstance(fk, dict):
                raise TableMappingError(
                    f"tables[{file_key!r}].foreign_keys entries must be objects"
                )
            column = str(fk.get("column", "")).strip()
            target = _validate_label(str(fk.get("target", "")))
            edge = _validate_edge(str(fk.get("edge", "")))
            direction = str(fk.get("direction", "out")).lower()
            if direction not in {"in", "out"}:
                raise TableMappingError(
                    f"tables[{file_key!r}].foreign_keys.direction must be 'in' or 'out', got {direction!r}"
                )
            if not column:
                raise TableMappingError(
                    f"tables[{file_key!r}].foreign_keys.column is required"
                )
            edge_props_raw = fk.get("edge_properties") or []
            if not isinstance(edge_props_raw, list):
                raise TableMappingError(
                    f"tables[{file_key!r}].foreign_keys.edge_properties must be a list"
                )
            edge_props = tuple(str(c) for c in edge_props_raw)
            fks.append(ForeignKey(
                column=column,
                target=target,
                edge=edge,
                direction=direction,
                edge_properties=edge_props,
            ))

        parsed[file_key] = TableSpec(
            file=file_key,
            label=label,
            primary_key=pk,
            node_properties=node_props,
            foreign_keys=tuple(fks),
        )

    # Cross-reference check: every fk.target must be a label declared somewhere.
    declared_labels = {spec.label for spec in parsed.values()}
    for spec in parsed.values():
        for fk in spec.foreign_keys:
            if fk.target not in declared_labels:
                raise TableMappingError(
                    f"tables[{spec.file!r}] foreign_keys references unknown target label "
                    f"{fk.target!r}; declared labels: {sorted(declared_labels)}"
                )

    # Duplicate label check.
    seen: set[str] = set()
    for spec in parsed.values():
        if spec.label in seen:
            raise TableMappingError(
                f"Duplicate label {spec.label!r} across multiple tables in mapping"
            )
        seen.add(spec.label)

    return TableMapping(tables=parsed)
