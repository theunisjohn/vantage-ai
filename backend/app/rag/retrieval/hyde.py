"""HyDE — Hypothetical Document Embeddings.

Generate a plausible answer to the query and embed *that* instead of (or
alongside) the raw query. The synthetic document tends to land closer to
real passages in embedding space than the question itself.
"""

from __future__ import annotations

from ...llm.base import LLMClient

_SYSTEM = (
    "Write a short, factual passage (3-5 sentences) that directly answers "
    "the user's question as if it were excerpted from a reference document. "
    "Write the passage in the SAME LANGUAGE and script as the user's "
    "question — never translate it into another language. Use a neutral, "
    "encyclopedic tone. Do not hedge, do not mention that you are an AI, and "
    "do not refer to the question. Output only the passage itself."
)


async def generate_hypothetical_document(client: LLMClient, query: str) -> str | None:
    query = (query or "").strip()
    if not query:
        return None
    try:
        resp = await client.complete(
            [{"role": "user", "content": query}],
            system=_SYSTEM,
        )
    except Exception:
        return None
    text = (resp.content or "").strip()
    return text or None
