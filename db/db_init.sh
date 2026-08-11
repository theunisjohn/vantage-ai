#!/usr/bin/env bash
# Initialize the Vantage database from the SQL assets in this directory,
# executed over the network from the app container (which bakes in db/ and has
# postgresql-client). This lets the database run as a stock paradedb image with
# no custom build — the app owns schema provisioning.
#
# Creates the prefect + mlflow roles/databases, installs extensions and creates
# the app/runtime schemas (all idempotent — safe every boot), then applies the
# canonical schema dumps. The dumps are raw CREATE statements (not idempotent),
# so they run only when the app schema is still empty, mimicking postgres
# initdb's once-only behavior on a fresh volume.
#
# Connects as POSTGRES_USER, which is the bootstrap superuser of the paradedb
# image (needed for CREATE ROLE/DATABASE/EXTENSION). Credentials + host come
# from the environment (.env, plus the docker-compose POSTGRES_HOST override).
set -Eeuo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export PGHOST="${POSTGRES_HOST:-db}"
export PGPORT="${POSTGRES_PORT:-5432}"
export PGUSER="${POSTGRES_USER:-postgres}"
export PGPASSWORD="${POSTGRES_PASSWORD:-}"

postgres_db="${POSTGRES_DB:-postgres}"

prefect_user="${PREFECT_USER:-prefect}"
prefect_password="${PREFECT_PASSWORD:-prefect}"
prefect_db="${PREFECT_DB:-vantage_prefect}"

mlflow_user="${MLFLOW_USER:-mlflow}"
mlflow_password="${MLFLOW_PASSWORD:-mlflow}"
mlflow_db="${MLFLOW_DB:-vantage_mlflow}"

create_role_and_db() {
  local role="$1" password="$2" db="$3"

  echo "Creating role '${role}' and database '${db}'..."
  psql -v ON_ERROR_STOP=1 --dbname "postgres" <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${role}') THEN
    CREATE ROLE "${role}" LOGIN PASSWORD '${password}';
  ELSE
    ALTER ROLE "${role}" WITH LOGIN PASSWORD '${password}';
  END IF;
END
\$\$;
SQL
  psql -v ON_ERROR_STOP=1 --dbname "postgres" -tAc \
    "SELECT 1 FROM pg_database WHERE datname = '${db}'" | grep -q 1 \
    || psql -v ON_ERROR_STOP=1 --dbname "postgres" \
         -c "CREATE DATABASE \"${db}\" OWNER \"${role}\""
}

create_role_and_db "${prefect_user}" "${prefect_password}" "${prefect_db}"
create_role_and_db "${mlflow_user}" "${mlflow_password}" "${mlflow_db}"

databases=("postgres" "${postgres_db}" "${prefect_db}" "${mlflow_db}")

for db_name in "${databases[@]}"; do
  if [[ -z "${db_name}" ]]; then
    continue
  fi

  echo "Creating extensions in database '${db_name}'..."
  psql -v ON_ERROR_STOP=1 --dbname "${db_name}" <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_search;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
SQL
done

echo "Creating schemas in database '${postgres_db}'..."
psql -v ON_ERROR_STOP=1 --dbname "${postgres_db}" <<'SQL'
CREATE SCHEMA IF NOT EXISTS app;
CREATE SCHEMA IF NOT EXISTS runtime;
SQL

# Apply the canonical schema dumps only when the app schema is still empty.
# runtime first — app.group references the runtime.classification enum.
app_table_count="$(psql -tAc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'app'" \
  --dbname "${postgres_db}")"

if [[ "${app_table_count//[[:space:]]/}" -eq 0 ]]; then
  echo "Applying schema tables (runtime, then app)..."
  psql -v ON_ERROR_STOP=1 --dbname "${postgres_db}" -f "${script_dir}/runtime_schema_tables.sql"
  psql -v ON_ERROR_STOP=1 --dbname "${postgres_db}" -f "${script_dir}/app_schema_tables.sql"
else
  echo "app schema already has ${app_table_count// /} tables; skipping schema dumps"
fi

# Low-privilege role that retrieval transactions SET LOCAL ROLE into so the RLS
# policies in runtime_schema_tables.sql actually apply — the app's connection
# role owns the tables and would otherwise bypass RLS. NOLOGIN: only reachable
# via SET ROLE. Roles and grants are cluster-level, so pg_dump leaves them out
# of the schema dumps and they are provisioned here instead. Idempotent.
echo "Creating RAG reader role in database '${postgres_db}'..."
psql -v ON_ERROR_STOP=1 --dbname "${postgres_db}" <<'SQL'
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vantage_rag_reader') THEN
    CREATE ROLE vantage_rag_reader NOLOGIN;
  END IF;
END $$;
GRANT USAGE ON SCHEMA runtime TO vantage_rag_reader;
GRANT SELECT ON runtime.chunks, runtime.documents TO vantage_rag_reader;
-- Let the connecting role (which the app also connects as) SET ROLE into it.
GRANT vantage_rag_reader TO CURRENT_USER;
SQL
