from functools import lru_cache
from typing import Any

from secrets_vault import SecretsVault

from .config import get_settings


class SecretsVaultAccessError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _build_vault() -> SecretsVault:
    """Build the vault once and load its contents into memory.

    Why: ``vault.load()`` reads and decrypts the secrets file from disk. The
    previous implementation called it on every ``get_secret``, so a single
    chat message decrypted the vault N times. The vault is a process-local
    singleton — writes go through ``set_secret`` / ``delete_secret`` below,
    which mutate the same instance and persist via ``save()``, so we never
    need to reload from disk.
    """
    settings = get_settings()
    try:
        vault = SecretsVault(
            secrets_filepath=settings.secrets_vault_filepath,
            master_key_filepath=settings.secrets_vault_master_key_filepath,
        )
    except Exception as exc:
        raise SecretsVaultAccessError(f"Could not open secrets vault: {exc}") from exc
    try:
        vault.load()
    except Exception as exc:
        raise SecretsVaultAccessError(f"Could not load secrets vault: {exc}") from exc
    return vault


def _get_vault() -> SecretsVault:
    return _build_vault()


def get_secret(key: str, default: Any = None) -> Any:
    return _get_vault().get(key, default)


def set_secret(key: str, value: Any) -> None:
    set_secrets({key: value})


def set_secrets(values: dict[str, Any]) -> None:
    vault = _get_vault()
    for key, value in values.items():
        vault.set(key, value)
    try:
        vault.save()
    except Exception as exc:
        raise SecretsVaultAccessError(f"Could not write secrets: {exc}") from exc


def delete_secret(key: str) -> None:
    vault = _get_vault()
    vault.delete(key)
    try:
        vault.save()
    except Exception as exc:
        raise SecretsVaultAccessError(f"Could not delete secret: {exc}") from exc
