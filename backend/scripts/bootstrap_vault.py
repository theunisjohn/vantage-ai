"""Idempotently ensure the secrets vault exists and holds a jwt_secret_key.

Run by scripts/init.sh on a fresh system, where master.key and
secrets.yml.enc are no longer committed to git (see .gitignore). Safe to
re-run: an existing vault is opened in place and an existing jwt_secret_key
is left untouched — only missing pieces are created.

This deliberately does NOT call app.core.config.get_settings(): that would
try to validate the full Settings model, which requires the very
jwt_secret_key this script is here to create. We only need the vault file
paths, which are pure path computation and safe to import.
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from secrets_vault import SecretsVault

from app.core.config import (
    _secrets_vault_filepath,
    _secrets_vault_master_key_filepath,
)

# Length of the generated URL-safe JWT signing secret (bytes of entropy).
JWT_SECRET_ENTROPY_BYTES = 48


def ensure_vault() -> None:
    vault_path = _secrets_vault_filepath()
    key_path = _secrets_vault_master_key_filepath()

    if Path(vault_path).exists() and Path(key_path).exists():
        vault = SecretsVault(
            secrets_filepath=vault_path,
            master_key_filepath=key_path,
        )
        vault.load()
        print(f"vault present at {vault_path}")
    else:
        vault, _master_key = SecretsVault.create(
            secrets_filepath=vault_path,
            master_key_filepath=key_path,
        )
        # create() seeds an example `database-url`; start from an empty vault
        # so the only secret we own is the one we generate below.
        for key in list(vault.secrets.keys()):
            vault.delete(key)
        vault.save()
        print(f"created new vault at {vault_path} and master key at {key_path}")

    if vault.get("jwt_secret_key") in (None, ""):
        vault.set("jwt_secret_key", secrets.token_urlsafe(JWT_SECRET_ENTROPY_BYTES))
        vault.save()
        print("generated a new jwt_secret_key")
    else:
        print("jwt_secret_key already present; leaving it unchanged")


if __name__ == "__main__":
    ensure_vault()
