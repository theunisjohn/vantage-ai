from __future__ import annotations

import uuid
from typing import Any

from ..orm.models.documents import Classification
from ..orm.models.ingestion import Ingestion

# Kinds that carry governed runtime settings (collection_id + classification).
# Tabular is included: its typed nodes/edges are stamped with collection_id so
# the security layer applies to tabular graph data too. (The ``tables`` mapping
# config passes through normalize_runtime_config untouched.)
_RUNTIME_CONFIG_KINDS = {"rag", "graph", "tabular"}


def supports_runtime_config(kind: str) -> bool:
    return kind in _RUNTIME_CONFIG_KINDS


def normalize_runtime_config(
    kind: str,
    config: dict[str, Any] | None,
) -> dict[str, Any]:
    normalized = dict(config or {})
    if not supports_runtime_config(kind):
        return normalized

    if "collection_id" in normalized:
        collection_id = normalized["collection_id"]
        if collection_id in (None, ""):
            normalized["collection_id"] = None
        elif isinstance(collection_id, uuid.UUID):
            normalized["collection_id"] = str(collection_id)
        elif isinstance(collection_id, str):
            normalized["collection_id"] = str(uuid.UUID(collection_id.strip()))
        else:
            raise ValueError("config.collection_id must be a UUID string or null.")

    if "classification" in normalized:
        raw_classification = normalized["classification"]
        normalized["classification"] = Classification(
            raw_classification or Classification.UNCLASSIFIED.value
        ).value

    return normalized


def runtime_settings_from_config(
    kind: str,
    config: dict[str, Any] | None,
) -> tuple[uuid.UUID | None, Classification]:
    if not supports_runtime_config(kind):
        return None, Classification.UNCLASSIFIED

    normalized = normalize_runtime_config(kind, config)
    raw_collection_id = normalized.get("collection_id")
    raw_classification = normalized.get(
        "classification", Classification.UNCLASSIFIED.value
    )

    return (
        uuid.UUID(raw_collection_id) if raw_collection_id else None,
        Classification(raw_classification),
    )


def runtime_settings_for_ingestion(
    ingestion: Ingestion,
    config: dict[str, Any] | None,
) -> tuple[uuid.UUID | None, Classification]:
    """Resolve runtime settings (collection_id, classification) from an
    already-loaded ``IngestionConfig`` dict. The caller is responsible for
    pulling the dict via :func:`repo.get_latest_ingestion_config_dict` —
    keeping the lookup at the orchestrator boundary avoids extra round-trips
    inside pipeline-hot paths."""
    return runtime_settings_from_config(ingestion.kind, config)
