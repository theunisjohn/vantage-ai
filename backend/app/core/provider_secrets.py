"""Shared helpers for LLM/embedding provider secret storage.

The vault key convention ``<namespace>.<provider_id>.<field>`` is reused across
every place that needs to round-trip secret config fields into the encrypted
vault (``backend/app/core/secrets_vault.py``). Keep this module free of
router/framework deps so it can be imported from service layers, factories and
ingestion jobs alike.
"""

from __future__ import annotations

import json
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from .secrets_vault import delete_secret, get_secret, set_secret


ProviderNamespace = Literal["llm_provider", "embedding_provider"]


# ---------------------------------------------------------------------------
# Registry access
# ---------------------------------------------------------------------------

def _registry_path() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "llm_providers_registry.json"


@lru_cache(maxsize=1)
def _load_registry() -> dict[str, dict]:
    data = json.loads(_registry_path().read_text(encoding="utf-8"))
    return {p["key"]: p for p in data["providers"]}


def get_provider_spec(provider_key: str) -> dict:
    registry = _load_registry()
    if provider_key not in registry:
        raise ValueError(
            f"Unknown provider '{provider_key}'. Valid: {list(registry.keys())}"
        )
    return registry[provider_key]


def secret_fields(provider_key: str) -> set[str]:
    spec = get_provider_spec(provider_key)
    fields: set[str] = set()
    for f in spec.get("required_config_fields", []) + spec.get("optional_config_fields", []):
        if f.get("field_type") == "password":
            fields.add(f["key"])
    return fields


# ---------------------------------------------------------------------------
# Vault key helpers
# ---------------------------------------------------------------------------

def vault_key(namespace: ProviderNamespace, provider_id: uuid.UUID, field: str) -> str:
    return f"{namespace}.{provider_id}.{field}"


def extract_and_store_secrets(
    namespace: ProviderNamespace,
    provider_id: uuid.UUID,
    provider_key: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    """Pull secret fields out of ``config`` into the vault, return non-secret config."""
    secrets = secret_fields(provider_key)
    clean_config: dict[str, Any] = {}
    for key, value in config.items():
        if key in secrets:
            set_secret(vault_key(namespace, provider_id, key), value)
        else:
            clean_config[key] = value
    return clean_config


def inject_secrets(
    namespace: ProviderNamespace,
    provider_id: uuid.UUID,
    provider_key: str,
    config: dict[str, Any] | None,
) -> dict[str, Any]:
    """Merge vault-stored secrets back into ``config`` for in-memory use."""
    result = dict(config or {})
    for field in secret_fields(provider_key):
        value = get_secret(vault_key(namespace, provider_id, field))
        if value is not None:
            result[field] = value
    return result


def delete_provider_secrets(
    namespace: ProviderNamespace,
    provider_id: uuid.UUID,
    provider_key: str,
) -> None:
    for field in secret_fields(provider_key):
        try:
            delete_secret(vault_key(namespace, provider_id, field))
        except Exception:
            pass
