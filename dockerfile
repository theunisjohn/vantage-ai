# Self-contained Vantage app image: backend (FastAPI + MLflow + Prefect) and
# the built SvelteKit frontend, baked in so the image runs without a repo
# checkout. See scripts/start.sh for the entrypoint that initializes and
# launches the tier. Local dev overrides this via docker-compose.override.yml
# (bind mount + sleep infinity), so the baked code is shadowed there.
#
# Built as three stages so the compile toolchain (build-essential, libpq-dev,
# git, uv) stays in the builder stages and never ships in the runtime image:
#   frontend  — builds the SvelteKit node server
#   deps      — resolves the Python dependency set into /usr/local
#   (runtime) — copies both in, adds only what's needed to run

# --- Stage 1: build the frontend into a self-hostable node server -------------
FROM node:22-slim AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build && npm prune --omit=dev

# --- Stage 2: resolve Python dependencies -------------------------------------
# Has the compile toolchain so any sdist-only deps can build. Installs the
# locked set from backend/uv.lock straight into the system interpreter
# (/usr/local) — no venv — which the runtime stage copies wholesale. The
# project itself is virtual (pyproject `package = false`), so `uv sync` installs
# only dependencies and needs no application source here.
FROM python:3.12-slim AS deps

ENV UV_PROJECT_ENVIRONMENT=/usr/local \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential git libpq-dev ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11.13 /uv /uvx /bin/

WORKDIR /workspace/backend
COPY backend/pyproject.toml backend/uv.lock ./
# No BuildKit cache mount: this is a release image built infrequently, so each
# build fetches the locked wheels fresh from the index rather than keeping a
# ~2 GB uv cache around between builds. UV_LINK_MODE=copy still materializes
# real files under /usr/local so the runtime stage's COPY carries the packages.
# (--no-cache tells uv not to write its own cache dir inside this layer either.)
RUN uv sync --frozen --no-dev --no-cache

# --- Stage 3: runtime image ---------------------------------------------------
FROM python:3.12-slim

# Runtime-only system deps. Node 22 (NodeSource) runs the built frontend server;
# postgresql-client provides pg_isready / psql for the entrypoint. No compiler,
# git, or libpq-dev here — those lived only in the deps stage. psycopg ships its
# own libpq (via the binary wheel), and postgresql-client pulls libpq5 for psql.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl postgresql-client ca-certificates gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Python dependency set (site-packages + console scripts: uvicorn, prefect, …)
# resolved in the deps stage. Both stages share the same python:3.12-slim base,
# so /usr/local is layout-compatible.
COPY --from=deps /usr/local /usr/local

# Headless Chromium for the web connector (render_js). The crawler calls
# chromium.launch(headless=True) with no channel, which uses the smaller
# chromium-headless-shell, so --only-shell is sufficient (the full browser isn't
# needed). --with-deps pulls the system libraries Chromium needs on slim images.
RUN playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

# Bake application code + init assets. .dockerignore keeps venvs, caches,
# secrets and node_modules out of the context.
WORKDIR /workspace
COPY backend/ ./backend/
COPY db/ ./db/
COPY scripts/ ./scripts/
COPY env_example ./

# Built frontend server + its production node_modules from the build stage.
COPY --from=frontend /fe/build ./frontend/build
COPY --from=frontend /fe/node_modules ./frontend/node_modules
COPY --from=frontend /fe/package.json ./frontend/package.json

RUN chmod +x scripts/start.sh scripts/init.sh db/db_init.sh

# 5173 frontend (browser-facing) · 8000 backend · 4200 prefect · 5000 mlflow
EXPOSE 5173 8000 4200 5000

ENTRYPOINT ["bash", "scripts/start.sh"]
