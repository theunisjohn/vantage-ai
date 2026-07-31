"""Registry-backed helpers for skills."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .logger import get_logger

logger = get_logger("CORE/SKILL")

_TYPE_CHECKS: dict[str, tuple[type, ...]] = {
    "boolean": (bool,),
    "numeric": (int, float),
    "dropdown": (str,),
    "text": (str,),
    "textarea": (str,),
    "password": (str,),
}


def _config_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "config"


@lru_cache(maxsize=1)
def load_skill_registry() -> dict[str, dict[str, Any]]:
    path = _config_dir() / "skill_registry.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {s["key"]: s for s in data.get("skills", [])}


def get_skill_spec(identifier: str) -> dict[str, Any]:
    registry = load_skill_registry()
    try:
        return registry[identifier]
    except KeyError:
        raise ValueError(
            f"Unknown skill identifier '{identifier}'. Valid: {sorted(registry)}"
        ) from None


def _is_field_active(field_spec: dict[str, Any], cfg: dict[str, Any]) -> bool:
    """Return True when the field's ``visible_when`` clause (if any) is
    satisfied by the submitted config. Mirrors the form's
    ``isFieldVisible`` so save-side validation agrees with the UI."""
    clause = field_spec.get("visible_when") or {}
    if not clause:
        return True
    for sibling_key, allowed in clause.items():
        live = cfg.get(sibling_key)
        if not isinstance(live, str) or live not in allowed:
            return False
    return True


def validate_skill_config(
    identifier: str,
    config: dict[str, Any],
    *,
    partial: bool = False,
) -> dict[str, Any]:
    """Validate ``config`` against the registry spec for ``identifier``.

    Returns the normalized config dict. Raises :class:`ValueError` on any
    schema violation.
    """
    spec = get_skill_spec(identifier)
    required_fields = spec.get("required_config_keys", [])
    optional_fields = spec.get("optional_config_keys", [])

    field_specs: dict[str, dict[str, Any]] = {}
    required_keys: set[str] = set()
    for field in required_fields:
        field_specs[field["key"]] = field
        required_keys.add(field["key"])
    for field in optional_fields:
        field_specs[field["key"]] = field

    cfg = dict(config or {})

    # Keys prefixed with '_' are internal/backend-managed (e.g. tool discovery
    # caches). They bypass the spec — the registry never declares them and
    # the form never renders them.
    unknown = {k for k in cfg if not k.startswith("_")} - set(field_specs)
    if unknown:
        raise ValueError(
            f"Unknown skill config fields for '{identifier}': {sorted(unknown)}. "
            f"Allowed: {sorted(field_specs)}"
        )

    for key in list(cfg):
        if key.startswith("_"):
            continue
        value = cfg[key]
        if isinstance(value, str) and value.strip() == "":
            cfg.pop(key)

    if not partial:
        # A required field is only required when its ``visible_when`` clause
        # matches the submitted config (or is absent). Required fields hidden
        # by the current discriminator value (e.g. SearXNG-only knobs while
        # the operator picked Tavily) are skipped — the form never rendered
        # them, so the payload legitimately won't contain them.
        effective_required = {
            k for k in required_keys if _is_field_active(field_specs[k], cfg)
        }
        missing = effective_required - set(cfg)
        if missing:
            raise ValueError(
                f"Missing required skill config fields for '{identifier}': {sorted(missing)}"
            )

    for key, value in cfg.items():
        if key.startswith("_"):
            continue
        field_type = field_specs[key].get("field_type")
        expected = _TYPE_CHECKS.get(field_type or "")
        if expected and not isinstance(value, expected):
            names = " or ".join(t.__name__ for t in expected)
            raise ValueError(f"Skill field '{key}' must be {names}")
        if field_type == "dropdown":
            options = {o.get("key") for o in field_specs[key].get("options", [])}
            if options and value not in options:
                raise ValueError(
                    f"Skill field '{key}' must be one of {sorted(options)}"
                )

    logger.log(f"Validated skill config for identifier '{identifier}'")
    return cfg
