"""pgvector-backed vector store.

Embeddings are stored in per-dimension columns on ``runtime.chunks`` —
``embedding_384``, ``embedding_1536``, etc. — so providers of different widths
(local 384-dim, OpenAI 1536-dim) coexist in one table. The column is chosen
from the vector's length; retrieval compares only same-dimension vectors.
Queries use cosine distance (``<=>``) with a per-column IVFFlat index.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.logger import get_logger
from .rls import classification_scope as _classification_scope
from .setup import embedding_column_name, ensure_embedding_column

logger = get_logger("RAG/VECTOR_STORE")


@dataclass
class ChunkHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    content: str
    source_uri: str
    section_title: str | None
    page_number: int | None
    score: float


def _vec_literal(embedding: list[float]) -> str:
    return "[" + ",".join(str(v) for v in embedding) + "]"


async def store_embedding(
    db: AsyncSession,
    *,
    chunk_id: uuid.UUID,
    embedding: list[float],
) -> None:
    column = await ensure_embedding_column(await db.connection(), len(embedding))
    await db.execute(
        text(f"UPDATE runtime.chunks SET {column} = :vec WHERE id = :id"),
        {"vec": _vec_literal(embedding), "id": chunk_id},
    )


async def store_embeddings_batch(
    db: AsyncSession,
    *,
    rows: list[tuple[uuid.UUID, list[float]]],
) -> None:
    if not rows:
        return
    # All chunks from one ingestion share an embedder, so they share a width;
    # create the column once, then write every row to it.
    dim = len(rows[0][1])
    column = await ensure_embedding_column(await db.connection(), dim)
    for chunk_id, embedding in rows:
        if len(embedding) != dim:
            raise ValueError(
                f"Embedding dimension mismatch within batch: expected {dim}, "
                f"got {len(embedding)} for chunk {chunk_id}"
            )
        await db.execute(
            text(f"UPDATE runtime.chunks SET {column} = :vec WHERE id = :id"),
            {"vec": _vec_literal(embedding), "id": chunk_id},
        )


async def query(
    db: AsyncSession,
    *,
    embedding: list[float],
    k: int = 5,
    collection_id: uuid.UUID | None = None,
    data_source_ids: list[uuid.UUID] | None = None,
    classification: str | None = None,
    allowed_collection_ids: list[str] | None = None,
) -> list[ChunkHit]:
    """Find the k nearest chunks by cosine distance.

    Runs the read under the low-privilege ``vantage_rag_reader`` role (the app
    role is a superuser and would bypass RLS) with the caller's max
    ``classification`` and group-granted ``allowed_collection_ids`` set, so
    Postgres RLS filters rows by classification level and collection grant.
    Missing classification fails closed to UNCLASSIFIED; missing/empty
    collection grants fail closed to **no rows**. The role is reset
    immediately after the SELECT so later queries in the same transaction
    keep the app's normal privileges.
    """
    vec_literal = _vec_literal(embedding)

    # Match the query vector to its dimension's column so only same-width
    # chunks are compared. Rows embedded with a different provider live in a
    # different column (NULL here) and are naturally excluded.
    column = embedding_column_name(len(embedding))

    where_clauses = [f"c.{column} IS NOT NULL"]
    params: dict = {"vec": vec_literal, "k": k}

    if collection_id is not None:
        where_clauses.append("d.collection = :collection_id")
        params["collection_id"] = collection_id

    if data_source_ids:
        where_clauses.append("d.data_source_id = ANY(:data_source_ids)")
        params["data_source_ids"] = list(data_source_ids)

    where_sql = "WHERE " + " AND ".join(where_clauses)

    sql = f"""
        SELECT
            c.id            AS chunk_id,
            c.document_id   AS document_id,
            c.content       AS content,
            d.source_uri    AS source_uri,
            c.section_title AS section_title,
            c.page_number   AS page_number,
            1 - (c.{column} <=> CAST(:vec AS vector)) AS score
        FROM runtime.chunks c
        JOIN runtime.documents d ON d.id = c.document_id
        {where_sql}
        ORDER BY c.{column} <=> CAST(:vec AS vector)
        LIMIT :k
    """

    async with _classification_scope(db, classification, allowed_collection_ids):
        result = await db.execute(text(sql), params)
        rows = result.mappings().all()

    # Observability for multi-embedder workspaces: shows which dimension column
    # each retrieval hit and how many chunks came back, so a query spanning two
    # data sources with different-width embedders produces one line per source.
    ds_repr = (
        ",".join(str(d) for d in data_source_ids) if data_source_ids else "all"
    )
    logger.log(
        f"vector query: dim={len(embedding)} column={column} "
        f"data_sources={ds_repr} hits={len(rows)}"
    )

    return [
        ChunkHit(
            chunk_id=row["chunk_id"],
            document_id=row["document_id"],
            content=row["content"],
            source_uri=row["source_uri"],
            section_title=row["section_title"],
            page_number=row["page_number"],
            score=float(row["score"]),
        )
        for row in rows
    ]
