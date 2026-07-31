"""Idempotently initialize the MLflow tracking database schema.

`mlflow db upgrade` fails on a fresh database: MLflow's alembic migrations
assume the base tables already exist (they are created by the store's
create_all, not by the first migration), so the first ALTER hits a missing
`metrics` table. Constructing the SqlAlchemyStore runs create_all followed by
migrate-to-head — the correct from-scratch initialization, and idempotent on
later runs.

Reuses the app's own settings (mlflow_backend_store_uri is derived from the
same credentials the backend uses), so the init can never drift from runtime.
Run after the secrets vault is bootstrapped, since get_settings() requires it.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mlflow.store.tracking.sqlalchemy_store import SqlAlchemyStore

from app.core.config import get_settings


def main() -> None:
    settings = get_settings()
    SqlAlchemyStore(settings.mlflow_backend_store_uri, settings.mlflow_artifact_root)
    print("mlflow tracking database initialized")


if __name__ == "__main__":
    main()
