import argparse
import sys
from pathlib import Path

from secrets_vault import SecretsVault

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings


def _build_vault() -> SecretsVault:
    settings = get_settings()
    return SecretsVault(
        secrets_filepath=settings.secrets_vault_filepath,
        master_key_filepath=settings.secrets_vault_master_key_filepath,
    )


def clear_secrets(*, yes: bool) -> None:
    vault = _build_vault()
    vault.load()
    keys = list(vault.secrets.keys())

    if not keys:
        print("Vault is already empty.")
        return

    print(f"About to delete {len(keys)} top-level entr{'y' if len(keys) == 1 else 'ies'}:")
    for key in keys:
        print(f"  - {key}")

    if not yes:
        answer = input("Continue? [y/N] ").strip().lower()
        if answer not in ("y", "yes"):
            print("Aborted.")
            return

    for key in keys:
        vault.delete(key)
    vault.save()
    print("Vault cleared.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete every entry from the configured vault.")
    parser.add_argument(
        "-y", "--yes", action="store_true", help="Skip the confirmation prompt.",
    )
    args = parser.parse_args()

    clear_secrets(yes=args.yes)


if __name__ == "__main__":
    main()
