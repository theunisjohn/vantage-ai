"""BM25 retrieval via ParadeDB ``pg_search``.

Uses the ``@@@`` operator against the ``chunks_bm25_idx`` index created in
``rag/setup.py``. Shares the ``ChunkHit`` shape with ``vector_store`` so the
adapter layer can mix results freely.

User text is passed through ``paradedb.match(field, query)`` rather than the
bareword ``column @@@ 'text'`` shortcut. The shortcut parses its right-hand
side as pg_search's mini query DSL (``field:term``, ``AND``/``OR``, ``-``,
quotes), so a perfectly normal user prompt — e.g. ``"remember this analysis
--user-id admin"`` — explodes with::

    could not parse query string 'content:(...)'.
    make sure to use column:term pairs, and to capitalize AND/OR.

``paradedb.match`` takes a raw string and tokenizes it server-side, so
colons / dashes / parens / quotes are all literal.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .rls import classification_scope
from .vector_store import ChunkHit


async def query(
    db: AsyncSession,
    *,
    query_text: str,
    k: int = 5,
    collection_id: uuid.UUID | None = None,
    data_source_ids: list[uuid.UUID] | None = None,
    classification: str | None = None,
    allowed_collection_ids: list[str] | None = None,
) -> list[ChunkHit]:
    """Top-k chunks ranked by BM25 score for ``query_text``.

    Runs under the low-privilege reader role with the caller's max
    ``classification`` and group-granted ``allowed_collection_ids`` set, so
    RLS on ``chunks`` / ``documents`` filters by classification level and
    collection grant (missing classification fails closed to UNCLASSIFIED;
    missing/empty grants fail closed to no rows).
    """
    q = (query_text or "").strip()
    if not q:
        return []

    # paradedb.match('field', :q) builds a Match query out of the raw user
    # text — no DSL parsing on the right-hand side. Critically, this is the
    # paradedb.match() builder function, not the bareword DSL.
    where_clauses = ["c.id @@@ paradedb.match('content', :q)"]
    params: dict = {"q": q, "k": k}

    if collection_id is not None:
        where_clauses.append("d.collection = :collection_id")
        params["collection_id"] = collection_id

    if data_source_ids:
        where_clauses.append("c.data_source_id = ANY(:data_source_ids)")
        params["data_source_ids"] = list(data_source_ids)

    where_sql = "WHERE " + " AND ".join(where_clauses)

    sql = f"""
        SELECT
            c.id                 AS chunk_id,
            c.document_id        AS document_id,
            c.content            AS content,
            d.source_uri         AS source_uri,
            c.section_title      AS section_title,
            c.page_number        AS page_number,
            paradedb.score(c.id) AS score
        FROM runtime.chunks c
        JOIN runtime.documents d ON d.id = c.document_id
        {where_sql}
        ORDER BY paradedb.score(c.id) DESC
        LIMIT :k
    """

    async with classification_scope(db, classification, allowed_collection_ids):
        result = await db.execute(text(sql), params)
        rows = result.mappings().all()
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
