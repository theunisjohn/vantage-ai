from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import get_settings
from .core.database import engine
from .core.logger import get_logger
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

logger = get_logger("APP/MAIN")


@asynccontextmanager
async def lifespan(app: FastAPI):
    import app.orm.models  # noqa: F401

    from sqlalchemy import text

    # Schema provisioning happens at system initialization (db/db_init.sh
    # applies db/runtime_schema_tables.sql + db/app_schema_tables.sql, which
    # carry every column, index, policy and role). Boot only backstops the
    # schemas and any table create_all knows about — it never alters tables.
    async with engine.begin() as conn:
        for schema in ("app", "runtime"):
            await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
        await conn.run_sync(Base.metadata.create_all)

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

    # Prefect deployments store the flow source directory as an absolute host
    # path, so a moved or renamed checkout leaves every scheduled run crashing
    # on a stale path. Repoint them at this process's own location on boot.
    # Best-effort: the Prefect API may not be up yet, and the app must still
    # boot without it.
    from .routers.v1.prefect.service import reconcile_deployment_working_dirs

    try:
        repointed = await reconcile_deployment_working_dirs()
        if repointed:
            logger.log(
                f"Repointed {repointed} Prefect deployment(s) to the current flow source path",
                level="info",
            )
    except Exception as exc:  # noqa: BLE001 - boot must not depend on Prefect
        logger.log(
            f"Skipped Prefect deployment path reconciliation: {exc}",
            level="warning",
        )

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
