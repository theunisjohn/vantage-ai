"""Row-level-security context for RAG retrieval reads.

The app connects to Postgres as a superuser/table-owner role, which bypasses
RLS. To make the classification policies on ``runtime.chunks`` / ``documents``
actually apply, the retrieval SELECT runs as the low-privilege
``vantage_rag_reader`` role with the caller's max classification set on
``app.classification_level``. The policy compares each row's classification
against that GUC; an unset/empty value fails closed to UNCLASSIFIED.

Crucially the role switch is scoped to **just the retrieval query** via a
context manager that ``RESET ROLE``s afterwards. The agent's session keeps one
long transaction open across many queries (data_source lookups, persistence,
…), so leaving the reader role active would deny those follow-up queries
(``permission denied for table data_source``).
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .setup import RAG_READER_ROLE

_VALID_CLASSIFICATIONS = {
    "UNCLASSIFIED",
    "INTERNAL",
    "CONFIDENTIAL",
    "SECRET",
    "TOP_SECRET",
}


def _validated_uuid_csv(values: Iterable[str] | None) -> str:
    """Comma-joined UUIDs for the collections GUC; anything non-UUID is
    dropped. Empty/None → '' → the documents policy matches no rows."""
    out: list[str] = []
    for value in values or []:
        try:
            out.append(str(uuid.UUID(str(value))))
        except (ValueError, AttributeError, TypeError):
            continue
    return ",".join(out)


@asynccontextmanager
async def classification_scope(
    db: AsyncSession,
    classification: str | None,
    collection_ids: Iterable[str] | None = None,
):
    """Run the enclosed retrieval query as the reader role with the caller's
    classification and collection grants set, then restore the original role.

    ``classification`` is validated and defaults to UNCLASSIFIED (fail closed)
    when missing/invalid. ``collection_ids`` are the document collections the
    caller's groups are granted; the documents policy only passes rows in one
    of them, so **no grants means no rows** — there is deliberately no
    'nothing selected = everything' fallback. The role name is a fixed
    constant — not user input — so the literal ``SET LOCAL ROLE`` is safe.
    ``RESET ROLE`` in the finally block keeps the switch from leaking to later
    queries in the same transaction; the GUCs are set with ``is_local`` so
    they revert at txn end.
    """
    level = (classification or "").upper()
    if level not in _VALID_CLASSIFICATIONS:
        level = "UNCLASSIFIED"
    await db.execute(
        text("SELECT set_config('app.classification_level', :lvl, true)"),
        {"lvl": level},
    )
    await db.execute(
        text("SELECT set_config('app.collection_ids', :ids, true)"),
        {"ids": _validated_uuid_csv(collection_ids)},
    )
    await db.execute(text(f"SET LOCAL ROLE {RAG_READER_ROLE}"))
    try:
        yield
    finally:
        await db.execute(text("RESET ROLE"))
