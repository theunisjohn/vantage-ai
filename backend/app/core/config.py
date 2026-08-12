"""Application settings, merged from exactly four sources (no hardcoded
defaults in the model — every field must be provided by one of them):

  1. backend/config/app_settings.json — settings that concern the app itself
     (name/version, auth policy, agent/RAG/graph tuning, logger, CORS).
  2. <repo root>/.env — infrastructure: hosts, ports, databases and the
     service credentials (postgres, mlflow, prefect, neo4j, minio). Copied
     from env_example by scripts/init.sh; docker-compose reads the same file.
  3. Process environment — container-side overrides of .env values
     (e.g. docker-compose sets POSTGRES_HOST=db).
  4. The secrets vault (secrets.yml.enc) — app-level secrets only
     (jwt_secret_key). Service passwords deliberately live in .env, not the
     vault, because docker-compose needs them to provision the services.

Precedence: app_settings.json < .env < process env < vault.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


def _backend_dir() -> Path:
    return Path(__file__).resolve().parents[2]


def _repo_root() -> Path:
    return _backend_dir().parent


def _config_dir() -> Path:
    return _backend_dir() / "config"


def _app_settings_path() -> Path:
    return _config_dir() / "app_settings.json"


def _secrets_vault_filepath() -> str:
    # SECRETS_VAULT_FILEPATH lets the distributable image point the vault at a
    # persistent volume (e.g. /data/vault/secrets.yml.enc) instead of the
    # baked-in backend/ dir, which a volume mount would otherwise shadow.
    # Unset (dev / host runs) falls back to the repo layout.
    import os

    return os.environ.get("SECRETS_VAULT_FILEPATH") or str(_backend_dir() / "secrets.yml.enc")


def _secrets_vault_master_key_filepath() -> str:
    import os

    return os.environ.get("MASTER_KEY_FILEPATH") or str(_backend_dir() / "master.key")


class AppLoggerSettings(BaseModel):
    enabled: bool
    output: Literal["console", "database"]


class Settings(BaseModel):
    app_name: str
    app_version: str
    environment: str
    debug: bool
    app_logger: AppLoggerSettings
    cors_origins: list[str]

    # JWT — secret from the vault, policy from app_settings.json
    jwt_secret_key: str
    jwt_algorithm: str
    access_token_expire_minutes: int
    refresh_token_expire_days: int
    refresh_token_max_lifetime_days: int
    refresh_token_absolute_limit: int

    # Postgres (.env)
    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    # Vault paths — derived from the repo layout in get_settings()
    secrets_vault_filepath: str
    secrets_vault_master_key_filepath: str

    # Agent + RAG (app_settings.json) — global fallbacks under per-workspace
    # config (WorkspaceConfig may override agent_max_iters/agent_http_timeout)
    agent_max_iters: int
    rag_vector_dim: int
    agent_http_timeout: float

    # Prefect — api url from .env, client behavior from app_settings.json,
    # flow source path derived from the repo layout in get_settings()
    prefect_api_url: str
    prefect_api_version: str | None
    prefect_api_timeout_seconds: int
    # Absolute path to the directory the flow code runs out of (the backend
    # dir). Supplies BOTH `path` and `job_variables["working_dir"]` on every
    # deployment — the process worker cds into working_dir and Prefect copies
    # `path` into the cwd, so keeping them equal makes that copy a no-op.
    # Derived in get_settings(), not configurable; see the note there.
    prefect_flow_source_path: str
    # Entrypoint as "<file>:<callable>", resolved relative to
    # prefect_flow_source_path (e.g. prefect_flows/http_ingest.py:the_flow).
    prefect_flow_entrypoint: str
    ingestion_api_base_url: str

    # Neo4j (.env)
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str
    neo4j_database: str

    # Graph pipeline (app_settings.json)
    graph_llm_max_chars_per_window: int
    graph_entity_types: list[str]
    graph_relation_types: list[str]
    graph_fuzz_threshold: int
    graph_cosine_threshold: float

    # MLflow — runs in-process on the app service alongside Prefect/FastAPI.
    # Per-workspace toggle lives in WorkspaceConfig.config["mlflow"]["enabled"];
    # mlflow_enabled below is the global kill switch (server + autolog).
    # Toggle/concurrency from app_settings.json; uri, artifact root and the
    # tracking-db credentials from .env.
    mlflow_enabled: bool
    mlflow_tracking_uri: str
    mlflow_artifact_root: str
    mlflow_autopilot_max_concurrency: int
    mlflow_db: str
    mlflow_user: str
    mlflow_password: str

    # MinIO — S3-compatible object store (docker-compose `minio` service).
    # Holds consumer-dashboard artifacts: toy-box tool outputs rendered to
    # files and text extracted from chat attachments. (.env)
    minio_endpoint_url: str
    minio_access_key: str
    minio_secret_key: str
    minio_artifacts_bucket: str

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def mlflow_backend_store_uri(self) -> str:
        return (
            f"postgresql+psycopg://{self.mlflow_user}:{self.mlflow_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.mlflow_db}"
        )


def _load_settings_file() -> dict:
    path = _app_settings_path()
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"App settings must be a JSON object: {path}")
    return payload


def _load_env_file() -> dict[str, object]:
    from dotenv import dotenv_values

    env_path = _repo_root() / ".env"
    if not env_path.exists():
        return {}
    allowed = set(Settings.model_fields.keys())
    out: dict[str, object] = {}
    for key, value in dotenv_values(env_path).items():
        if value is None:
            continue
        lowered = key.lower()
        if lowered in allowed:
            out[lowered] = value
    return out


def _load_process_env() -> dict[str, object]:
    """Overlay from the process environment (e.g. docker-compose
    `environment:` overrides such as POSTGRES_HOST=db). Takes precedence
    over the root .env, but not over the vault."""
    import os

    allowed = set(Settings.model_fields.keys())
    out: dict[str, object] = {}
    for key, value in os.environ.items():
        lowered = key.lower()
        if lowered in allowed and value != "":
            out[lowered] = value
    return out


def _load_vault_secrets() -> dict[str, str]:
    from secrets_vault import SecretsVault

    vault_path = _secrets_vault_filepath()
    key_path = _secrets_vault_master_key_filepath()

    if not Path(vault_path).exists() or not Path(key_path).exists():
        return {}

    vault = SecretsVault(
        secrets_filepath=vault_path,
        master_key_filepath=key_path,
    )
    vault.load()

    secret_keys = ["jwt_secret_key"]
    secrets = {}
    for key in secret_keys:
        value = vault.get(key)
        if value not in (None, ""):
            secrets[key] = str(value)
    return secrets


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    file_settings = _load_settings_file()
    env_settings = _load_env_file()
    process_env = _load_process_env()
    vault_secrets = _load_vault_secrets()
    return Settings.model_validate(
        {
            **file_settings,
            **env_settings,
            **process_env,
            **vault_secrets,
            # Always derived from this file's location, never configured: it is
            # written into both `path` and `job_variables["working_dir"]` on
            # every deployment, and those two must equal the directory the
            # worker actually runs out of (see create_prefect_deployment). A
            # configured value would freeze at whatever the checkout was called
            # when it was written and every flow run would crash after a move
            # or rename. The running process is the authority, so this
            # deliberately overrides any config source.
            "prefect_flow_source_path": str(_backend_dir()),
            "secrets_vault_filepath": _secrets_vault_filepath(),
            "secrets_vault_master_key_filepath": _secrets_vault_master_key_filepath(),
        }
    )
