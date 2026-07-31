"""Registry-backed helpers for data connectors and data sources."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .logger import get_logger

logger = get_logger("CORE/DATA_CONNECTOR")

_TYPE_CHECKS: dict[str, tuple[type, ...]] = {
    "boolean": (bool,),
    "list": (list,),
    "json": (dict, list, str),
}


def _config_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "config"


@lru_cache(maxsize=1)
def load_data_connector_registry() -> dict[str, dict[str, Any]]:
    path = _config_dir() / "data_connector_registry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {c["key"]: c for c in data.get("connectors", [])}


def get_data_connector_spec(vendor: str) -> dict[str, Any]:
    registry = load_data_connector_registry()
    try:
        return registry[vendor]
    except KeyError:
        raise ValueError(
            f"Unknown data connector vendor '{vendor}'. Valid: {sorted(registry)}"
        ) from None


def _validate_field_type(key: str, value: Any, field_type: str | None) -> None:
    expected = _TYPE_CHECKS.get(field_type or "")
    if expected and not isinstance(value, expected):
        names = " or ".join(t.__name__ for t in expected)
        raise ValueError(f"Field '{key}' must be {names}")


# ---------------------------------------------------------------------------
# Vendor-specific extra checks.
#
# The registry's `location_config` declares per-field requirements, which
# covers most vendors. A few vendors have a "one-of" requirement that the
# generic validator can't express. Those live here as small targeted hooks.
# ---------------------------------------------------------------------------

def _check_confluence_scope(config: dict[str, Any]) -> None:
    space_key = config.get("space_key")
    page_ids = config.get("page_ids")
    has_space = isinstance(space_key, str) and space_key.strip() != ""
    has_pages = isinstance(page_ids, list) and len(page_ids) > 0
    if not (has_space or has_pages):
        raise ValueError(
            "Confluence sources require either 'space_key' (whole space) "
            "or 'page_ids' (explicit list)."
        )
    if has_space and has_pages:
        raise ValueError(
            "Confluence sources accept either 'space_key' or 'page_ids', not both."
        )


_VENDOR_EXTRA_CHECKS = {
    "confluence": _check_confluence_scope,
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def validate_data_source_payload(
    vendor: str,
    *,
    config: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validate ``config`` against the catalogue spec for ``vendor`` and
    return the normalized config dict. Raises :class:`ValueError` on any
    schema violation.

    The catalogue declares three field groups for a data source:
      - ``location_config.fields`` — keys that point at *where* objects are
        addressed (bucket/prefix, path, urls, space_key, etc.). Each entry
        carries an explicit ``required`` flag.
      - ``required_config_fields`` — behavior knobs the user must set.
      - ``optional_config_fields`` — behavior knobs with sensible defaults.

    All three groups flatten into the persisted ``DataSource.config`` dict.
    """
    ds_spec = get_data_connector_spec(vendor).get("data_source", {})
    location_fields: list[dict[str, Any]] = ds_spec.get("location_config", {}).get(
        "fields", []
    )
    required_behavior_fields: list[dict[str, Any]] = ds_spec.get(
        "required_config_fields", []
    )
    optional_behavior_fields: list[dict[str, Any]] = ds_spec.get(
        "optional_config_fields", []
    )

    field_specs: dict[str, dict[str, Any]] = {}
    required_keys: set[str] = set()

    for field in location_fields:
        field_specs[field["key"]] = field
        if field.get("required") is True:
            required_keys.add(field["key"])
    for field in required_behavior_fields:
        field_specs[field["key"]] = field
        required_keys.add(field["key"])
    for field in optional_behavior_fields:
        field_specs[field["key"]] = field

    cfg = dict(config or {})

    unknown = set(cfg) - set(field_specs)
    if unknown:
        raise ValueError(
            f"Unknown data source config fields for '{vendor}': {sorted(unknown)}. "
            f"Allowed: {sorted(field_specs)}"
        )

    # Strip empty strings so they don't satisfy required checks.
    for key in list(cfg):
        value = cfg[key]
        if isinstance(value, str) and value.strip() == "":
            cfg.pop(key)

    missing = required_keys - set(cfg)
    if missing:
        raise ValueError(
            f"Missing required data source config fields for '{vendor}': {sorted(missing)}"
        )

    for key, value in cfg.items():
        _validate_field_type(key, value, field_specs[key].get("field_type"))

    extra_check = _VENDOR_EXTRA_CHECKS.get(vendor)
    if extra_check is not None:
        extra_check(cfg)

    logger.log(f"Validated data source config for vendor '{vendor}'")
    return cfg
