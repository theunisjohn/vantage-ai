# Start ONE app-tier service on the HOST (against the dockerized db/neo4j/minio),
# for local development. Each service runs in the foreground — open a separate
# terminal per service, or background them yourself.
#
#   make prefect    # Prefect server (UI on http://localhost:4200)
#   make worker     # Prefect worker (needed for scheduled flow runs)
#   make backend    # FastAPI backend on :8000 (starts MLflow in-proc)
#   make frontend   # SvelteKit dev server on :5173
#
# Prereqs (already provisioned by scripts/init.sh):
#   * db / neo4j / minio running:  docker compose up -d --wait db neo4j minio
#   * backend venv:                (cd backend && uv sync --frozen)
#   * frontend deps:               (cd frontend && npm install)
#   * .env present at the repo root with the service credentials filled in.
#
# Env handling: .env is loaded, then POSTGRES_HOST is forced to localhost so the
# host process reaches the db via the published 127.0.0.1:5432 port (the checked-
# in .env sets POSTGRES_HOST=db for the in-container/distributable path).

SHELL := /bin/bash
REPO_ROOT := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))

# Shared recipe prelude: strict mode, run from the repo root, load .env into the
# environment (export every assignment), then override the postgres host for
# host-side runs. The backslashes are collapsed at parse time, so DEV_ENV is a
# single line that prefixes the shell command of every service target.
DEV_ENV = set -Eeuo pipefail; \
	cd $(REPO_ROOT); \
	if [[ ! -f .env ]]; then \
	  echo "ERROR: .env not found at repo root — run scripts/init.sh first" >&2; \
	  exit 1; \
	fi; \
	set -a; source .env; set +a; \
	export POSTGRES_HOST=localhost;

.PHONY: help prefect worker backend frontend

help:
	@echo "usage: make {prefect|worker|backend|frontend}"
	@echo
	@echo "  prefect    Prefect server on http://localhost:4200"
	@echo "  worker     Prefect worker (needed for scheduled flow runs)"
	@echo "  backend    FastAPI backend on http://localhost:8000 (MLflow in-proc on :5000)"
	@echo "  frontend   SvelteKit dev server on http://localhost:5173"

prefect:
	@$(DEV_ENV) \
	echo "==> prefect server on http://localhost:4200 (db: $${PREFECT_API_DATABASE_CONNECTION_URL%%@*}@...)"; \
	exec backend/.venv/bin/prefect server start --host 0.0.0.0 --port 4200

worker:
	@$(DEV_ENV) \
	pool="$${PREFECT_WORK_POOL:-default-agent-pool}"; \
	echo "==> ensuring work pool '$${pool}' and starting worker"; \
	backend/.venv/bin/prefect work-pool inspect "$$pool" >/dev/null 2>&1 \
	  || backend/.venv/bin/prefect work-pool create "$$pool" --type process; \
	exec backend/.venv/bin/prefect worker start --pool "$$pool"

backend:
	@$(DEV_ENV) \
	echo "==> FastAPI backend on http://localhost:8000 (MLflow starts in-process on :5000)"; \
	cd backend; \
	export PATH="$$PWD/.venv/bin:$$PATH"; \
	exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

frontend:
	@$(DEV_ENV) \
	echo "==> SvelteKit dev server on http://localhost:5173"; \
	cd frontend; \
	exec npm run dev -- --host 0.0.0.0 --port 5173
