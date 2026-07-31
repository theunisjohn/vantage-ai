#!/usr/bin/env bash
#
# Container entrypoint for the self-contained Vantage app image. Runs on
# `docker compose up` (distributable path) and initializes + launches the whole
# app tier in one container:
#
#   1. wait for postgres, then provision the database schema (db/db_init.sh
#      applies the SQL assets baked into this image — the db runs a stock image)
#   2. bootstrap the secrets vault (generates master.key + jwt_secret_key on a
#      persistent volume the first time)
#   3. run prefect + mlflow database migrations
#   4. launch prefect server, the FastAPI backend (which starts MLflow
#      in-process), and the SvelteKit node server (the browser-facing tier,
#      which proxies to FastAPI server-side)
#
# If any of the three long-running processes exits, the whole container exits
# non-zero so the restart policy replaces it.
set -Eeuo pipefail
cd /workspace

FRONTEND_HOST="${FRONTEND_HOST:-0.0.0.0}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
PG_HOST="${POSTGRES_HOST:-db}"
PG_PORT="${POSTGRES_PORT:-5432}"
PG_USER="${POSTGRES_USER:-app}"

# --- 1. wait for postgres -----------------------------------------------------
echo "==> waiting for postgres at ${PG_HOST}:${PG_PORT}"
for _ in $(seq 1 60); do
  if pg_isready -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -q; then
    break
  fi
  sleep 2
done
pg_isready -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -q || {
  echo "ERROR: postgres not reachable at ${PG_HOST}:${PG_PORT}" >&2
  exit 1
}

# --- 1b. database schema ------------------------------------------------------
echo "==> provisioning database schema"
bash db/db_init.sh

# --- 2. secrets vault ---------------------------------------------------------
echo "==> bootstrapping secrets vault"
python backend/scripts/bootstrap_vault.py

# --- 3. migrations ------------------------------------------------------------
echo "==> running prefect database migration"
prefect server database upgrade -y

echo "==> initializing mlflow tracking database"
python backend/scripts/init_mlflow_db.py

# --- 4. launch processes ------------------------------------------------------
echo "==> starting prefect server"
prefect server start --host 0.0.0.0 --port 4200 &
PREFECT_PID=$!

# Prefect work pool + worker. A deployment can't be created against a work pool
# that doesn't exist, so without this the scheduling UI fails with "Prefect API
# request failed" and no deployment is created. And even once created, scheduled
# runs only execute if a worker is polling that pool. Both are provisioned here
# so the single-container tier is self-sufficient. The pool name must match what
# the frontend sends when scheduling (default: default-agent-pool). Type
# "process" runs each flow run as a subprocess of the worker in this container,
# using the flow source baked at prefect_flow_source_path / _entrypoint.
PREFECT_WORK_POOL="${PREFECT_WORK_POOL:-default-agent-pool}"
echo "==> waiting for prefect API"
for _ in $(seq 1 60); do
  if prefect work-pool ls >/dev/null 2>&1; then break; fi
  sleep 2
done
echo "==> ensuring prefect work pool '${PREFECT_WORK_POOL}'"
prefect work-pool inspect "$PREFECT_WORK_POOL" >/dev/null 2>&1 \
  || prefect work-pool create "$PREFECT_WORK_POOL" --type process
echo "==> starting prefect worker on pool '${PREFECT_WORK_POOL}'"
prefect worker start --pool "$PREFECT_WORK_POOL" &
WORKER_PID=$!

echo "==> starting FastAPI backend on :${BACKEND_PORT}"
( cd backend && exec uvicorn app.main:app --host 0.0.0.0 --port "$BACKEND_PORT" ) &
BACKEND_PID=$!

echo "==> starting frontend (SvelteKit node server) on :${FRONTEND_PORT}"
( cd frontend && exec env HOST="$FRONTEND_HOST" PORT="$FRONTEND_PORT" node build ) &
FRONTEND_PID=$!

shutdown() {
  echo "==> shutting down"
  kill "$PREFECT_PID" "$WORKER_PID" "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap shutdown TERM INT

# Exit as soon as any of the three dies, so the container is replaced rather
# than limping along with a missing tier.
wait -n
echo "ERROR: a service process exited; stopping container" >&2
shutdown
exit 1
