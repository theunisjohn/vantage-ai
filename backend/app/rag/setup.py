"""One-time pgvector + RLS bootstrap for the RAG schema.

Call ``ensure_rag_schema(engine)`` during application startup (lifespan) to
install the pgvector extension, add the ``embedding`` vector column to the
``chunks`` table, create the classification enum/ordering function, and apply
RLS policies.

These statements are idempotent — safe to run on every boot.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from ..core.logger import get_logger

logger = get_logger("RAG/SETUP")

_SCHEMA = "runtime"

# Dimensions Vantage supports for embeddings. A pre-sized pgvector column +
# ivfflat index exists for each, so an embedding provider must emit one of
# these widths. 384 = local all-MiniLM, 768 = many HF/Ollama models,
# 1024 = mxbai/e5-large, 1536 = OpenAI text-embedding-3-small/ada-002.
# The provider save flow probes the model and rejects any other dimension.
SUPPORTED_EMBEDDING_DIMS = (384, 768, 1024, 1536)

# Boot provisions a column per supported dimension (same tuple).
_COMMON_EMBEDDING_DIMS = SUPPORTED_EMBEDDING_DIMS


def embedding_column_name(dim: int) -> str:
    """Per-dimension embedding column, e.g. dim=384 -> 'embedding_384'.

    Chunks store their vector in the column matching their model's output
    dimension so providers of different widths (local 384, OpenAI 1536) can
    coexist in one table. Retrieval compares only same-dim vectors.
    """
    if dim <= 0:
        raise ValueError(f"Embedding dimension must be positive, got {dim}")
    return f"embedding_{dim}"


async def ensure_embedding_column(conn: AsyncConnection, dim: int) -> str:
    """Idempotently create the vector column + ivfflat index for ``dim``.

    Returns the column name. Safe to call on every store; the DDL is guarded
    by IF NOT EXISTS / duplicate_column so concurrent boots don't collide.
    """
    column = embedding_column_name(dim)
    await conn.execute(text(f"""
        DO $$ BEGIN
            ALTER TABLE {_SCHEMA}.chunks ADD COLUMN {column} vector({dim});
        EXCEPTION WHEN duplicate_column THEN NULL;
        END $$
    """))
    await conn.execute(text(f"""
        CREATE INDEX IF NOT EXISTS chunks_{column}_idx
        ON {_SCHEMA}.chunks USING ivfflat ({column} vector_cosine_ops)
        WITH (lists = 100)
    """))
    return column

_CLASSIFICATION_ORDER = f"""
CREATE OR REPLACE FUNCTION classification_rank(c {_SCHEMA}.classification)
RETURNS int LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE c
        WHEN 'UNCLASSIFIED'  THEN 0
        WHEN 'INTERNAL'      THEN 1
        WHEN 'CONFIDENTIAL'  THEN 2
        WHEN 'SECRET'        THEN 3
        WHEN 'TOP_SECRET'    THEN 4
    END;
$$;
"""

# Low-privilege role that retrieval transactions SET LOCAL ROLE into so RLS
# actually applies. The app's connection role is a superuser/owner and would
# otherwise bypass RLS entirely. NOLOGIN — it's only reached via SET ROLE.
RAG_READER_ROLE = "vantage_rag_reader"

# The retrieval queries set ``app.classification_level`` (the caller's max group
# classification, cached in the JWT) and the policy compares row classification
# against it. Unset/empty defaults to UNCLASSIFIED so a missing context fails
# closed to the lowest visibility (sees only public rows).
_POLICY_PREDICATE = (
    "classification_rank(classification) <= classification_rank("
    "coalesce(nullif(current_setting('app.classification_level', true), ''), "
    "'UNCLASSIFIED')::" + _SCHEMA + ".classification)"
)

# Documents additionally gate on the caller's collection grants
# (``app.collection_ids``: CSV of the collections granted to the user's
# groups). An unset/empty GUC yields a NULL array → the predicate is never
# true → **no grants means no rows**; documents outside any collection are
# likewise unreachable. There is deliberately no 'no grants = everything'
# fallback. Chunks carry no collection column, but both retrieval paths
# join documents, so this policy filters chunk hits too.
_DOC_POLICY_PREDICATE = _POLICY_PREDICATE + (
    " AND collection = ANY(string_to_array("
    "nullif(current_setting('app.collection_ids', true), ''), ',')::uuid[])"
)

_RLS_STATEMENTS: list[str] = [
    # Reader role + grants (idempotent).
    f"""DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{RAG_READER_ROLE}') THEN
            CREATE ROLE {RAG_READER_ROLE} NOLOGIN;
        END IF;
    END $$""",
    f"GRANT USAGE ON SCHEMA {_SCHEMA} TO {RAG_READER_ROLE}",
    f"GRANT SELECT ON {_SCHEMA}.chunks, {_SCHEMA}.documents TO {RAG_READER_ROLE}",
    # Let the connecting role (CURRENT_USER) SET ROLE into the reader.
    f"GRANT {RAG_READER_ROLE} TO CURRENT_USER",

    # Enable + FORCE RLS so even the table owner is subject to the policies.
    f"ALTER TABLE {_SCHEMA}.chunks ENABLE ROW LEVEL SECURITY",
    f"ALTER TABLE {_SCHEMA}.chunks FORCE ROW LEVEL SECURITY",
    f"ALTER TABLE {_SCHEMA}.documents ENABLE ROW LEVEL SECURITY",
    f"ALTER TABLE {_SCHEMA}.documents FORCE ROW LEVEL SECURITY",

    # Replace the read policies with the classification-GUC form. Dropping
    # first makes the predicate change idempotent across boots.
    f"DROP POLICY IF EXISTS chunk_read_policy ON {_SCHEMA}.chunks",
    f"DROP POLICY IF EXISTS doc_read_policy ON {_SCHEMA}.documents",
    f"CREATE POLICY chunk_read_policy ON {_SCHEMA}.chunks FOR SELECT USING ({_POLICY_PREDICATE})",
    f"CREATE POLICY doc_read_policy ON {_SCHEMA}.documents FOR SELECT USING ({_DOC_POLICY_PREDICATE})",
]


async def ensure_rag_schema(engine: AsyncEngine, *, vector_dim: int = 1536) -> None:
    """Idempotently bootstrap pgvector, embedding column, and RLS."""

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_search"))

        # Legacy single-dimension column, kept for back-compat with rows
        # written before per-dimension columns existed. New writes go to
        # embedding_{dim} (see ensure_embedding_column).
        await conn.execute(text(f"""
            DO $$ BEGIN
                ALTER TABLE {_SCHEMA}.chunks ADD COLUMN embedding vector({vector_dim});
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))

        # Provision per-dimension columns for the common providers up front.
        for dim in _COMMON_EMBEDDING_DIMS:
            await ensure_embedding_column(conn, dim)

        await conn.execute(text(f"""
            DO $$ BEGIN
                ALTER TABLE {_SCHEMA}.documents ADD COLUMN data_source_id uuid;
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))

        await conn.execute(text(f"""
            DO $$ BEGIN
                ALTER TABLE {_SCHEMA}.chunks ADD COLUMN data_source_id uuid;
            EXCEPTION WHEN duplicate_column THEN NULL;
            END $$
        """))

        await conn.execute(text(f"""
            UPDATE {_SCHEMA}.chunks c
               SET data_source_id = d.data_source_id
              FROM {_SCHEMA}.documents d
             WHERE c.document_id = d.id
               AND c.data_source_id IS NULL
        """))

        await conn.execute(text(f"""
            CREATE INDEX IF NOT EXISTS documents_data_source_id_idx
            ON {_SCHEMA}.documents (data_source_id)
        """))

        await conn.execute(text(f"""
            CREATE INDEX IF NOT EXISTS chunks_data_source_id_idx
            ON {_SCHEMA}.chunks (data_source_id)
        """))

        await conn.execute(text(f"""
            CREATE INDEX IF NOT EXISTS chunks_embedding_idx
            ON {_SCHEMA}.chunks USING ivfflat (embedding vector_cosine_ops)
            WITH (lists = 100)
        """))

        await conn.execute(text(f"""
            CREATE INDEX IF NOT EXISTS chunks_bm25_idx
            ON {_SCHEMA}.chunks
            USING bm25 (id, content, data_source_id)
            WITH (key_field = 'id')
        """))

        await conn.execute(text(_CLASSIFICATION_ORDER))

        for stmt in _RLS_STATEMENTS:
            await conn.execute(text(stmt))
