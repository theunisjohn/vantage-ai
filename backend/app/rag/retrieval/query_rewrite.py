"""Query rewrite — reformulate the user's raw question into a retrieval-optimized form."""

from __future__ import annotations

from ...llm.base import LLMClient

_SYSTEM = (
    "You rewrite user questions into concise, keyword-rich search queries "
    "optimized for semantic retrieval over a document corpus. Preserve the "
    "user's intent and all named entities. Write the rewritten query in the "
    "SAME LANGUAGE and script as the user's question — never translate it "
    "into another language. Strip conversational filler, pronouns referring "
    "to prior turns, and polite framing. Output only the rewritten query on "
    "a single line, with no quotes, prefix, or explanation."
)


async def rewrite_query(client: LLMClient, query: str) -> str:
    query = (query or "").strip()
    if not query:
        return query
    try:
        resp = await client.complete(
            [{"role": "user", "content": query}],
            system=_SYSTEM,
        )
    except Exception:
        return query
    rewritten = (resp.content or "").strip().strip('"').strip("'")
    return rewritten or query
