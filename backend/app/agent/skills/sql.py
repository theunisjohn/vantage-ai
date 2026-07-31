"""SQL workspace skill.

The skill exposes a single read-only query tool for each configured SQL skill
instance. The LLM may ask it to run SELECT queries, but the execution surface is
kept deliberately narrow: one statement, SELECT-only, and limited to the
workspace skill's configured table/view allowlist.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine

from ...core.logger import get_logger
from ...orm.models.workspace import Skill
from ..tool import FunctionTool, Tool, ToolContext

logger = get_logger("AGENT/SQL")

_DRIVER_NAMES = {
    "postgresql": "postgresql+asyncpg",
    "mysql": "mysql+asyncmy",
    "snowflake": "snowflake",
    "oracle": "oracle+oracledb",
}

# Dialects that only ship a synchronous SQLAlchemy driver. Their DB work runs
# on a worker thread (asyncio.to_thread) instead of the event loop.
_SYNC_DRIVERS = {"snowflake"}

_READ_ONLY_PREFIX = re.compile(r"^\s*(?:/\*.*?\*/\s*)*select\b", re.IGNORECASE | re.DOTALL)
_TABLE_REF = re.compile(
    r"\b(?:from|join)\s+([A-Za-z0-9_.$\"`\[\]]+)",
    re.IGNORECASE,
)
_BLOCKED_SQL = re.compile(
    r"\b(insert|update|delete|merge|drop|alter|create|truncate|grant|revoke|call|execute|exec|copy)\b",
    re.IGNORECASE,
)
_NAME_SANITIZE_RE = re.compile(r"[^a-zA-Z0-9_]+")


def build_sql_skill_tools(skill: Skill) -> list[Tool]:
    config = skill.config or {}
    driver_type = str(config.get("driver_type") or "").strip().lower()
    connection_string = str(config.get("connection_string") or "").strip()
    allowed_tables = _parse_table_list(config.get("query_tables"))
    slug = _slug(skill.name or "sql")
    max_rows = _coerce_int(config.get("max_rows"), default=100, minimum=1, maximum=500)
    timeout_seconds = _coerce_int(
        config.get("timeout_seconds"), default=30, minimum=1, maximum=120,
    )

    async def query_sql(args: dict[str, Any], ctx: ToolContext) -> str:
        question = str(args.get("question") or ctx.user_query or "").strip()
        query = str(args.get("query") or "").strip()
        limit = _coerce_int(args.get("limit"), default=max_rows, minimum=1, maximum=max_rows)
        if not connection_string:
            return json.dumps({"error": "SQL skill connection_string is not configured"})
        try:
            url = _engine_url(driver_type, connection_string)
        except ValueError as exc:
            return json.dumps({"error": str(exc)})

        try:
            if not query:
                if not question:
                    return json.dumps({"error": "question is required"})
                if ctx.llm_client is None:
                    return json.dumps({
                        "error": "SQL generation requires an active chat client",
                    })
                schema = await _fetch_schema(url, driver_type, allowed_tables)
                if not schema:
                    return json.dumps({
                        "error": (
                            "Could not inspect any configured query_tables; "
                            "check table names and database permissions."
                        )
                    })
                # No live sampling: train_samples only applies to the
                # Train Now flow. At chat time the LLM works from the
                # schema plus the cached training summary (if any).
                query = await _generate_sql(
                    ctx.llm_client,
                    question=question,
                    schema=schema,
                    allowed_tables=allowed_tables,
                    driver_type=driver_type,
                    limit=limit,
                )

            validation_error = _validate_query(query, allowed_tables)
            if validation_error:
                return json.dumps({
                    "error": validation_error,
                    "generated_sql": query,
                })
            rows = await asyncio.wait_for(
                _fetch_rows(url, driver_type, query, max_fetch=limit + 1),
                timeout=timeout_seconds,
            )
        except Exception as exc:  # noqa: BLE001
            return json.dumps({
                "error": f"{type(exc).__name__}: {exc}",
                "hint": _driver_hint(driver_type),
            })

        truncated = len(rows) > limit
        rows = rows[:limit]
        return json.dumps({
            "question": question or None,
            "generated_sql": query,
            "row_count": len(rows),
            "truncated": truncated,
            "max_rows": limit,
            "rows": [_jsonable(row) for row in rows],
        }, default=str)

    tables_listed = ', '.join(sorted(allowed_tables)) or '(none configured)'
    # Optional cached "training summary" — populated by the Train Now button
    # in the Skills UI (POST /data/skills/{skill_id}/train-sql). When set,
    # we splice it into the tool description so the LLM picks the right
    # tables / columns / business meaning without needing to re-introspect.
    training_summary = str(config.get("_training_summary") or "").strip()
    description = (
        f"Run a real SQL query against the relational database "
        f"'{skill.name}'. PREFER THIS TOOL for any question that "
        "involves aggregation (sum, count, average, min, max), "
        "filtering across many rows by a value (e.g. 'orders placed by "
        "X'), date ranges, joins, or top-N lookups. Reading a single "
        "row by primary key can also use this tool when the user "
        "needs computed fields (e.g. order total). The tool "
        "auto-generates a read-only SELECT from your question against "
        f"these tables: {tables_listed}. "
        "Do NOT use this tool for free-text / document search — that's "
        "what the rag_*/graph_* retrievers are for. Inserts, updates, "
        "deletes, DDL, stored procedures, and multi-statement scripts "
        "are blocked."
    )
    if training_summary:
        description = (
            f"{description}\n\nDatabase context (from training run):\n"
            f"{training_summary}"
        )
    return [
        FunctionTool(
            name=f"sql_query__{slug}",
            description=description,
            parameters={
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": (
                            "The user's natural-language data question to answer "
                            "from the configured SQL database."
                        ),
                    },
                    "query": {
                        "type": "string",
                        "description": (
                            "Optional pre-written single SELECT statement. Prefer "
                            "question unless SQL has already been generated."
                        ),
                    },
                    "limit": {
                        "type": "integer",
                        "description": (
                            f"Maximum rows to return, 1-{max_rows}. Defaults to {max_rows}."
                        ),
                    },
                },
                "required": ["question"],
            },
            fn=query_sql,
        )
    ]


def _engine_url(driver_type: str, connection_string: str) -> URL:
    driver = _DRIVER_NAMES.get(driver_type)
    if driver is None:
        raise ValueError(
            f"Unsupported SQL driver_type '{driver_type}'. "
            f"Expected one of: {sorted(_DRIVER_NAMES)}"
        )
    try:
        url = make_url(connection_string)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Invalid SQL connection_string: {exc}") from exc
    return url.set(drivername=driver)


def _parse_table_list(raw: Any) -> set[str]:
    if raw is None:
        return set()
    if isinstance(raw, str):
        values = raw.split(",")
    elif isinstance(raw, list):
        values = [str(v) for v in raw]
    else:
        values = [str(raw)]
    return {
        _normalise_table_name(v)
        for v in values
        if _normalise_table_name(v)
    }


def _validate_query(query: str, allowed_tables: set[str]) -> str | None:
    if not query:
        return "query is required"
    if ";" in query.rstrip(";"):
        return "multiple SQL statements are not allowed"
    query = query.rstrip(";").strip()
    if not _READ_ONLY_PREFIX.match(query):
        return "only SELECT statements are allowed"
    if _BLOCKED_SQL.search(query):
        return "query contains a blocked SQL operation"
    if not allowed_tables:
        return "SQL skill query_tables allowlist is empty"

    refs = {_normalise_table_name(m.group(1)) for m in _TABLE_REF.finditer(query)}
    refs.discard("")
    if not refs:
        return "query must reference at least one allowed table/view"
    unknown = sorted(ref for ref in refs if not _is_allowed_table_ref(ref, allowed_tables))
    if unknown:
        return (
            f"query references tables/views outside the allowlist: {unknown}. "
            f"Allowed: {sorted(allowed_tables)}"
        )
    return None


# ---------------------------------------------------------------------------
# Engine plumbing. Most dialects run natively async; drivers in _SYNC_DRIVERS
# (Snowflake) only ship a sync SQLAlchemy dialect, so each operation gets an
# async and a sync twin and the sync one runs via asyncio.to_thread. Engines
# are opened per operation and disposed immediately — skill calls are rare
# enough that connection reuse isn't worth a pool's lifetime management.
# ---------------------------------------------------------------------------


def _inspect_schema(sync_conn, allowed_tables: set[str]) -> str:
    inspector = inspect(sync_conn)
    blocks: list[str] = []
    for table_name in sorted(allowed_tables):
        schema_name, local_name = _split_schema_table(table_name)
        try:
            columns = inspector.get_columns(local_name, schema=schema_name)
        except Exception:
            columns = []
        if not columns:
            continue
        rendered_cols = []
        for col in columns:
            name = col.get("name")
            col_type = col.get("type")
            nullable = "nullable" if col.get("nullable") else "not null"
            rendered_cols.append(f"  - {name}: {col_type} ({nullable})")
        blocks.append(f"Table {table_name}:\n" + "\n".join(rendered_cols))
    return "\n\n".join(blocks)


async def _fetch_schema(url: URL, driver_type: str, allowed_tables: set[str]) -> str:
    if driver_type in _SYNC_DRIVERS:
        return await asyncio.to_thread(_fetch_schema_sync, url, allowed_tables)
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            return await conn.run_sync(
                lambda sync_conn: _inspect_schema(sync_conn, allowed_tables)
            )
    finally:
        await engine.dispose()


def _fetch_schema_sync(url: URL, allowed_tables: set[str]) -> str:
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            return _inspect_schema(conn, allowed_tables)
    finally:
        engine.dispose()


async def _fetch_rows(
    url: URL, driver_type: str, query: str, *, max_fetch: int,
) -> list[dict[str, Any]]:
    if driver_type in _SYNC_DRIVERS:
        return await asyncio.to_thread(_fetch_rows_sync, url, query, max_fetch)
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text(query))
            return [dict(row) for row in result.mappings().fetchmany(max_fetch)]
    finally:
        await engine.dispose()


def _fetch_rows_sync(url: URL, query: str, max_fetch: int) -> list[dict[str, Any]]:
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            result = conn.execute(text(query))
            return [dict(row) for row in result.mappings().fetchmany(max_fetch)]
    finally:
        engine.dispose()


def _render_sample_block(table_name: str, rows) -> str:
    return (
        f"Sample rows from {table_name}:\n"
        + json.dumps([_jsonable(dict(row)) for row in rows], default=str)
    )


def _log_sample_failure(table_name: str, exc: Exception) -> None:
    logger.log(
        f"sample fetch failed for {table_name}: {type(exc).__name__}: {exc}",
        level="warning",
    )


async def _fetch_samples(
    url: URL,
    driver_type: str,
    allowed_tables: set[str],
    *,
    limit: int,
) -> tuple[str, dict[str, int]]:
    """Pull up to ``limit`` sample rows per table. Returns the rendered
    prompt blocks plus the rows *actually* fetched per table — tables that
    error out or are empty are skipped and simply absent from the counts."""
    if limit <= 0:
        return "", {}
    if driver_type in _SYNC_DRIVERS:
        return await asyncio.to_thread(
            _fetch_samples_sync, url, driver_type, allowed_tables, limit
        )
    blocks: list[str] = []
    counts: dict[str, int] = {}
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            for table_name in sorted(allowed_tables):
                sql, params = _sample_query(table_name, driver_type, limit)
                try:
                    result = await conn.execute(text(sql), params)
                    rows = result.mappings().fetchmany(limit)
                except Exception as exc:  # noqa: BLE001 — sampling is best-effort
                    _log_sample_failure(table_name, exc)
                    # A failed statement poisons the transaction on some
                    # backends (notably PostgreSQL) — roll back so later
                    # tables still sample.
                    try:
                        await conn.rollback()
                    except Exception:  # noqa: BLE001
                        pass
                    continue
                if not rows:
                    continue
                counts[table_name] = len(rows)
                blocks.append(_render_sample_block(table_name, rows))
    finally:
        await engine.dispose()
    return "\n\n".join(blocks), counts


def _fetch_samples_sync(
    url: URL,
    driver_type: str,
    allowed_tables: set[str],
    limit: int,
) -> tuple[str, dict[str, int]]:
    blocks: list[str] = []
    counts: dict[str, int] = {}
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            for table_name in sorted(allowed_tables):
                sql, params = _sample_query(table_name, driver_type, limit)
                try:
                    result = conn.execute(text(sql), params)
                    rows = result.mappings().fetchmany(limit)
                except Exception as exc:  # noqa: BLE001 — sampling is best-effort
                    _log_sample_failure(table_name, exc)
                    try:
                        conn.rollback()
                    except Exception:  # noqa: BLE001
                        pass
                    continue
                if not rows:
                    continue
                counts[table_name] = len(rows)
                blocks.append(_render_sample_block(table_name, rows))
    finally:
        engine.dispose()
    return "\n\n".join(blocks), counts


async def _generate_sql(
    llm_client,
    *,
    question: str,
    schema: str,
    allowed_tables: set[str],
    driver_type: str,
    limit: int,
) -> str:
    system = (
        "You generate read-only SQL for a database query tool. Return ONLY a "
        "JSON object with one key, query. The query must be a single SELECT "
        "statement, must not contain semicolons, comments, CTEs, DDL, DML, "
        "stored procedure calls, or multiple statements. Use only the provided "
        "tables and columns. Include a row limit appropriate for the SQL dialect "
        "when useful."
    )
    user = (
        f"Dialect: {driver_type}\n"
        f"Allowed tables: {', '.join(sorted(allowed_tables))}\n"
        f"Maximum rows requested: {limit}\n\n"
        f"Schema:\n{schema}\n\n"
        f"Question:\n{question}"
    )
    resp = await llm_client.complete(
        [{"role": "user", "content": user}],
        system=system,
    )
    payload = _extract_json_object(resp.content or "")
    query = str(payload.get("query") or "").strip()
    return query.rstrip(";").strip()


def _extract_json_object(text_value: str) -> dict[str, Any]:
    text_value = text_value.strip()
    if text_value.startswith("```"):
        text_value = re.sub(r"^```(?:json)?\s*", "", text_value, flags=re.IGNORECASE)
        text_value = re.sub(r"\s*```$", "", text_value)
    try:
        data = json.loads(text_value)
    except json.JSONDecodeError:
        start = text_value.find("{")
        end = text_value.rfind("}")
        if start < 0 or end <= start:
            return {}
        try:
            data = json.loads(text_value[start:end + 1])
        except json.JSONDecodeError:
            return {}
    return data if isinstance(data, dict) else {}


def _normalise_table_name(value: str) -> str:
    name = value.strip().strip(",")
    if not name:
        return ""
    parts = [
        p.strip().strip('"`[]').lower()
        for p in name.split(".")
        if p.strip().strip('"`[]')
    ]
    return ".".join(parts)


def _split_schema_table(value: str) -> tuple[str | None, str]:
    parts = value.split(".")
    if len(parts) == 1:
        return None, parts[0]
    return ".".join(parts[:-1]), parts[-1]


def _is_allowed_table_ref(ref: str, allowed_tables: set[str]) -> bool:
    if ref in allowed_tables:
        return True
    if "." in ref:
        return False
    return any(allowed == ref or allowed.endswith(f".{ref}") for allowed in allowed_tables)


def _sample_query(
    table_name: str, driver_type: str, limit: int,
) -> tuple[str, dict[str, Any]]:
    ref = _quote_table_ref(table_name, driver_type)
    if driver_type == "oracle":
        return f"SELECT * FROM {ref} FETCH FIRST :limit ROWS ONLY", {"limit": limit}
    if driver_type == "snowflake":
        # Inline the already-validated int — Snowflake's support for bind
        # variables in LIMIT varies by interface.
        return f"SELECT * FROM {ref} LIMIT {int(limit)}", {}
    return f"SELECT * FROM {ref} LIMIT :limit", {"limit": limit}


def _quote_table_ref(table_name: str, driver_type: str) -> str:
    parts = table_name.split(".")
    if driver_type == "mysql":
        return ".".join(f"`{part.replace('`', '``')}`" for part in parts)
    if driver_type in ("oracle", "snowflake"):
        # Names arrive lowercased by _normalise_table_name, but Oracle and
        # Snowflake store unquoted identifiers UPPERCASE in the catalog and
        # quoting makes the lookup case-sensitive — quote the uppercased
        # name so "orders" matches the table created as ORDERS.
        return ".".join(
            f'"{part.upper().replace(chr(34), chr(34) + chr(34))}"' for part in parts
        )
    return ".".join(f'"{part.replace(chr(34), chr(34) + chr(34))}"' for part in parts)


def _coerce_int(raw: Any, *, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _driver_hint(driver_type: str) -> str:
    if driver_type == "snowflake":
        return (
            "Snowflake connection strings look like "
            "snowflake://USER:PASSWORD@ACCOUNT_IDENTIFIER/DATABASE/SCHEMA"
            "?warehouse=WAREHOUSE&role=ROLE — the account identifier (e.g. "
            "myorg-myaccount) goes in the host position, with no port."
        )
    if driver_type == "oracle":
        return "Oracle uses python-oracledb in thin mode unless the connection requires thick mode."
    return ""


# ---------------------------------------------------------------------------
# Training — introspect the configured DB and synthesise a natural-language
# summary the agent runtime can splice into the tool description.
#
# Called by ``POST /data/skills/{skill_id}/train-sql``. Keeps the I/O paths
# (engine open / inspect / sample) in this module because they're already
# implemented correctly here (driver quoting, async-engine lifecycle, table
# allowlist coercion). The endpoint stays a thin wrapper.
# ---------------------------------------------------------------------------


async def train_sql_skill(
    config: dict[str, Any],
    llm_client: Any,
) -> dict[str, Any]:
    """Inspect the configured DB and ask the LLM to write a context summary.

    Returns a JSON-ready dict::

        {
          "summary": "<plain text the LLM produced>",
          "tables_introspected": ["schema.table", …],
          "sample_count": <int — total sample rows actually pulled>,
          "sample_rows": {"schema.table": <rows actually pulled>, …},
          "driver_type": "<postgresql|mysql|...>",
        }

    Raises ``ValueError`` on misconfiguration (bad driver, empty connection
    string, no allowed tables, schema inspection turned up nothing). The
    caller maps those to HTTP 400.
    """
    driver_type = str(config.get("driver_type") or "").strip().lower()
    connection_string = str(config.get("connection_string") or "").strip()
    allowed_tables = _parse_table_list(config.get("query_tables"))
    sample_limit = _coerce_int(
        config.get("train_samples"), default=5, minimum=0, maximum=25,
    )

    if not connection_string:
        raise ValueError("SQL skill connection_string is not configured")
    if not allowed_tables:
        raise ValueError(
            "SQL skill query_tables is empty — add at least one table/view "
            "before training."
        )

    url = _engine_url(driver_type, connection_string)
    schema = await _fetch_schema(url, driver_type, allowed_tables)
    samples, sample_rows = await _fetch_samples(
        url,
        driver_type,
        allowed_tables,
        limit=sample_limit,
    )

    if not schema:
        raise ValueError(
            "Could not inspect any of the configured query_tables. Check "
            "table names and the database user's permissions."
        )

    summary = await _summarise_sql_context(
        llm_client,
        driver_type=driver_type,
        allowed_tables=allowed_tables,
        schema=schema,
        samples=samples,
    )

    return {
        "summary": summary,
        "tables_introspected": sorted(allowed_tables),
        "sample_count": sum(sample_rows.values()),
        "sample_rows": sample_rows,
        "sample_limit": sample_limit,
        "driver_type": driver_type,
    }


async def _summarise_sql_context(
    llm_client: Any,
    *,
    driver_type: str,
    allowed_tables: set[str],
    schema: str,
    samples: str,
) -> str:
    """Ask the LLM to write a short prose summary of the configured DB.

    Output is plain text intended to be spliced into the SQL tool's
    description. We deliberately ask the model NOT to write SQL — the
    summary should describe entities, relationships, naming patterns,
    and any inferable business meaning that helps it generate better
    queries at chat time.
    """
    system = (
        "You write concise database documentation. Given a table schema and "
        "small sample rows, produce a plain-text briefing the next reader "
        "can use to write correct SQL against this database. Cover: what "
        "each table represents, primary key / join columns, any obvious "
        "relationships, value conventions you can infer from samples, and "
        "important caveats (e.g. soft-delete flags, status enums). Do NOT "
        "write SQL. Keep it under 350 words."
    )
    user = (
        f"Dialect: {driver_type}\n"
        f"Tables: {', '.join(sorted(allowed_tables))}\n\n"
        f"Schema:\n{schema}\n\n"
        f"Sample rows:\n{samples or '(no sample rows pulled)'}"
    )
    resp = await llm_client.complete(
        [{"role": "user", "content": user}],
        system=system,
    )
    return (resp.content or "").strip()


def _slug(name: str) -> str:
    value = _NAME_SANITIZE_RE.sub("_", name.strip().lower()).strip("_")
    return value or "sql"
