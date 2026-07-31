#!/usr/bin/env bash
#
# Initialize the full Vantage stack from scratch, for LOCAL DEVELOPMENT
# (docker-compose.override.yml bind-mounts the working tree and idles the app
# container; this script then provisions and prints how to start each service).
#
# For the distributable, self-contained path instead, skip the override and let
# the app image initialize itself:
#     docker compose -f docker-compose.yml up
#
#   1. copy env_example -> .env (existing .env is backed up first) and fill
#      its blank secrets with freshly generated random values
#   2. wipe all docker containers + volumes (postgres, neo4j, minio)
#   3. build the app image (deps from backend/uv.lock via uv, no venv)
#   4. start db/neo4j/minio — a fresh postgres volume runs db/db_init.sh,
#      db/app_schema_tables.sql and db/runtime_schema_tables.sql via initdb
#   5. start the app container and run the mlflow + prefect db migrations
#   6. bootstrap the secrets vault (create master.key + secrets.yml.enc and
#      generate a jwt_secret_key if absent — these are not committed to git)
#
# Usage: scripts/init.sh [-y|--yes] [--keep-env]
#   -y, --yes     skip the confirmation prompt
#   --keep-env    keep an existing .env instead of overwriting it

set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

YES=0
KEEP_ENV=0
for arg in "$@"; do
  case "$arg" in
    -y|--yes) YES=1 ;;
    --keep-env) KEEP_ENV=1 ;;
    *) echo "unknown option: $arg" >&2; exit 1 ;;
  esac
done

if [[ "$YES" -ne 1 ]]; then
  echo "This wipes ALL docker volumes: postgres, neo4j and minio data are lost."
  read -r -p "Continue? [y/N] " answer
  case "$answer" in
    y|Y|yes|YES) ;;
    *) echo "aborted"; exit 1 ;;
  esac
fi

# --- 1. .env -----------------------------------------------------------------
WROTE_ENV=0
if [[ -f .env && "$KEEP_ENV" -eq 1 ]]; then
  echo "==> keeping existing .env"
else
  if [[ -f .env ]] && ! cmp -s env_example .env; then
    backup=".env.bak.$(date +%Y%m%d%H%M%S)"
    cp .env "$backup"
    echo "==> backed up existing .env to ${backup}"
  fi
  cp env_example .env
  WROTE_ENV=1
  echo "==> wrote .env from env_example"
fi

# env_example ships with blank secrets (so the distributable never bakes in
# credentials); for local dev, fill any we just copied with random values.
if [[ "$WROTE_ENV" -eq 1 ]]; then
  gen_secret() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32; }
  set_env() {  # set_env KEY VALUE — rewrite the KEY= line in .env
    local key="$1" val="$2" tmp
    tmp="$(mktemp)"
    awk -v k="$key" -v v="$val" '
      $0 ~ "^[[:space:]]*" k "[[:space:]]*=" { print k "=" v; next }
      { print }
    ' .env >"$tmp" && mv "$tmp" .env
  }
  minio_pw="$(gen_secret)"
  prefect_pw="$(gen_secret)"
  set_env POSTGRES_PASSWORD "$(gen_secret)"
  set_env MLFLOW_PASSWORD   "$(gen_secret)"
  set_env PREFECT_PASSWORD  "$prefect_pw"
  set_env NEO4J_PASSWORD    "$(gen_secret)"
  set_env MINIO_ROOT_USER     "minioadmin"
  set_env MINIO_ROOT_PASSWORD "$minio_pw"
  set_env MINIO_ACCESS_KEY    "minioadmin"
  set_env MINIO_SECRET_KEY    "$minio_pw"
  set_env PREFECT_API_DATABASE_CONNECTION_URL \
    "postgresql+asyncpg://prefect:${prefect_pw}@localhost:5432/vantage_prefect"
  echo "==> generated random secrets into .env"
fi

# Pull single values out of .env without sourcing it (values are URL-safe by
# convention, see env_example).
envval() {
  sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" .env | tail -1
}
POSTGRES_USER_VAL="$(envval POSTGRES_USER)"
POSTGRES_DB_VAL="$(envval POSTGRES_DB)"

# --- 2. clean slate ----------------------------------------------------------
echo "==> removing containers and volumes"
docker compose down --volumes --remove-orphans

# --- 3. app image ------------------------------------------------------------
echo "==> building app image (uv sync --frozen from backend/uv.lock)"
docker compose build app

# --- 4. infrastructure -------------------------------------------------------
echo "==> starting db, neo4j, minio (stock images)"
docker compose up -d --wait db neo4j minio

# --- 5. app container + schema + vault + migrations --------------------------
echo "==> starting app container"
docker compose up -d app

# The db is a stock image, so the app provisions the schema over the network
# from the SQL assets in db/ (bind-mounted in dev). Idempotent: safe to re-run.
echo "==> provisioning database schema"
docker compose exec -T app bash db/db_init.sh

table_count="$(docker compose exec -T db psql -U "$POSTGRES_USER_VAL" -d "$POSTGRES_DB_VAL" -tAc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('app','runtime')")"
echo "==> database initialized: ${table_count//[[:space:]]/} tables in schemas app+runtime"
if [[ "${table_count//[[:space:]]/}" -eq 0 ]]; then
  echo "ERROR: no tables were created — db/db_init.sh did not run" >&2
  exit 1
fi

# Bootstrap the vault first: the mlflow init below reads settings via
# get_settings(), which requires the vault's jwt_secret_key. Run inside the
# container (secrets-vault is guaranteed installed there); the bind-mounted
# backend/ means the created master.key + secrets.yml.enc land on the host too.
# Idempotent: keeps an existing vault and jwt_secret_key.
echo "==> bootstrapping secrets vault"
docker compose exec -T app python backend/scripts/bootstrap_vault.py

echo "==> running prefect database migration"
docker compose exec -T app prefect server database upgrade -y

echo "==> initializing mlflow tracking database"
docker compose exec -T app python backend/scripts/init_mlflow_db.py

cat <<'EOF'

Done. The stack is initialized:

  postgres  localhost:5432  (databases: vantage_app, vantage_prefect, vantage_mlflow)
  neo4j     http://localhost:7474  /  bolt://localhost:7687
  minio     http://localhost:9001  (console)
  app       container 'app' (deps installed system-wide, no venv)

Start services inside the app container:

  prefect:  docker compose exec -d app prefect server start --host 0.0.0.0
  backend:  docker compose exec -d app bash -c \
              'cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000'
            (MLflow is started by the backend on port 5000 when enabled)
  frontend: docker compose exec -d app bash -c \
              'cd frontend && npm install && npm run dev -- --host 0.0.0.0'
EOF
