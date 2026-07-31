from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import get_settings
from .core.database import engine
from .orm.models.base import Base
from .routers.v1.admin import router as admin_router
from .routers.v1.auth import router as auth_router
from .routers.v1.chat import router as chat_router
from .routers.v1.data import router as data_router
from .routers.v1.graph import router as graph_router
from .routers.v1.ingestion import management_router as ingestion_management_router
from .routers.v1.ingestion import router as ingestion_router
from .routers.v1.llm import router as llm_router
from .routers.v1.optimizer import router as optimizer_router
from .routers.v1.prefect import router as prefect_router
from .routers.v1.prompt import router as prompt_router
from .routers.v1.public_api import router as public_api_router
from .routers.v1.system import router as system_router
from .routers.v1.workspace import router as workspace_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    import app.orm.models  # noqa: F401

    from sqlalchemy import text

    async with engine.begin() as conn:
        for schema in ("app", "runtime"):
            await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
        await conn.run_sync(Base.metadata.create_all)
        # create_all never alters existing tables — columns added after a
        # table first shipped need idempotent DDL (same pattern as rag/setup).
        await conn.execute(text("""
            DO $$ BEGIN
                ALTER TABLE app.experiment ADD COLUMN pre_actualize_snapshot json;
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))
        # User lifecycle status superseding the old is_active flag. The
        # backfill only runs when the column is first added (a duplicate
        # column aborts the whole block), so re-activated users are never
        # re-blocked on later boots.
        await conn.execute(text("""
            DO $$ BEGIN
                ALTER TABLE app."user" ADD COLUMN status varchar(16);
                UPDATE app."user"
                    SET status = CASE WHEN is_active THEN 'active' ELSE 'blocked' END;
                ALTER TABLE app."user" ALTER COLUMN status SET DEFAULT 'active';
                ALTER TABLE app."user" ALTER COLUMN status SET NOT NULL;
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))
        await conn.execute(text("""
            DO $$ BEGIN
                ALTER TABLE app."user" ADD COLUMN invite_token_hash varchar(64);
                ALTER TABLE app."user" ADD COLUMN invite_expires_at timestamptz;
                ALTER TABLE app."user" ADD COLUMN ui_prefs json;
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))
        await conn.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_app_user_invite_token_hash
                ON app."user" (invite_token_hash)
        """))
        await conn.execute(text("""
            DO $$ BEGIN
                ALTER TABLE app."user" ADD COLUMN reset_token_hash varchar(64);
                ALTER TABLE app."user" ADD COLUMN reset_expires_at timestamptz;
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))
        await conn.execute(text("""
            CREATE INDEX IF NOT EXISTS ix_app_user_reset_token_hash
                ON app."user" (reset_token_hash)
        """))
        # Fixed embedding providers can't be deleted via the API. The
        # normalization after the ADD COLUMN also repairs a hand-added
        # nullable column (NULLs → false) so the NOT NULL always holds.
        await conn.execute(text("""
            DO $$ BEGIN
                ALTER TABLE app.embedding_provider ADD COLUMN is_fixed boolean;
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))
        await conn.execute(text("""
            UPDATE app.embedding_provider SET is_fixed = false WHERE is_fixed IS NULL
        """))
        await conn.execute(text("""
            ALTER TABLE app.embedding_provider
                ALTER COLUMN is_fixed SET DEFAULT false,
                ALTER COLUMN is_fixed SET NOT NULL
        """))
        # Email is the login identifier: enforce case-insensitive uniqueness.
        # Swallow failures (pre-existing duplicate emails) so boot never
        # breaks; the app-level 409 checks still apply.
        await conn.execute(text("""
            DO $$ BEGIN
                CREATE UNIQUE INDEX IF NOT EXISTS uq_app_user_email_lower
                    ON app."user" (lower(email));
            EXCEPTION WHEN others THEN NULL;
            END $$
        """))

    from .rag.setup import ensure_rag_schema

    settings = get_settings()
    await ensure_rag_schema(engine, vector_dim=settings.rag_vector_dim)

    from .core.prompt_library_seed import seed_prompt_library
    await seed_prompt_library(engine)

    # MLflow tracking server runs in-process on the app container alongside
    # FastAPI/Prefect/Node. Start a best-effort: a failure here is logged
    # and chat continues to work — autolog detects an unreachable server
    # and no-ops.
    from .mlflow.server import start_mlflow_server, stop_mlflow_server

    start_mlflow_server()

    # Background alert monitor: per-agent token/latency thresholds and
    # failed-pipeline notifications (Config & Settings → Notifications).
    from .core.alerts import start_alert_monitor, stop_alert_monitor

    start_alert_monitor()

    yield

    await stop_alert_monitor()

    stop_mlflow_server()

    from .graph.neo4j_client import close_neo4j_client

    await close_neo4j_client()
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(admin_router)
    application.include_router(auth_router)
    application.include_router(chat_router)
    application.include_router(data_router)
    application.include_router(graph_router)
    application.include_router(ingestion_router)
    application.include_router(ingestion_management_router)
    application.include_router(llm_router)
    application.include_router(optimizer_router)
    application.include_router(prefect_router)
    application.include_router(prompt_router)
    application.include_router(system_router)
    application.include_router(workspace_router)
    # Public, API-key-authed surface (/api/<slug>/...). Registered last so the
    # internal literal-prefix routers take precedence in matching.
    application.include_router(public_api_router)

    @application.get("/health", tags=["system"])
    async def health():
        return {"status": "ok"}

    return application


app = create_app()
