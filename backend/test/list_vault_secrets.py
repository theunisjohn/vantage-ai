import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from secrets_vault import SecretsVault

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings


def _flatten_secrets(value: Any, *, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, Mapping):
        flattened: dict[str, Any] = {}
        for key, nested_value in value.items():
            nested_prefix = f"{prefix}.{key}" if prefix else str(key)
            flattened.update(_flatten_secrets(nested_value, prefix=nested_prefix))
        return flattened

    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        flattened: dict[str, Any] = {}
        for index, nested_value in enumerate(value):
            nested_prefix = f"{prefix}.{index}" if prefix else str(index)
            flattened.update(_flatten_secrets(nested_value, prefix=nested_prefix))
        return flattened

    return {prefix: value}


def _build_vault() -> SecretsVault:
    settings = get_settings()
    return SecretsVault(
        secrets_filepath=settings.secrets_vault_filepath,
        master_key_filepath=settings.secrets_vault_master_key_filepath,
    )


def list_secrets() -> None:
    vault = _build_vault()
    print(
        json.dumps(
            _flatten_secrets(vault.secrets),
            indent=2,
            sort_keys=True,
            default=str,
        )
    )


def delete_secret(key: str) -> None:
    vault = _build_vault()
    vault.delete(key)
    vault.save()
    print(f"Deleted secret: {key}")


def main() -> None:
    parser = argparse.ArgumentParser(description="List or delete secrets from the configured vault.")
    parser.add_argument("--delete", dest="delete_key", help="Delete a secret by its dot-path key.")
    args = parser.parse_args()

    if args.delete_key:
        delete_secret(args.delete_key)
        return

    list_secrets()


if __name__ == "__main__":
    main()
