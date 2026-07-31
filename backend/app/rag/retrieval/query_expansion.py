"""Query expansion — generate paraphrased variants to broaden vector recall."""

from __future__ import annotations

from ...llm.base import LLMClient

_SYSTEM_TEMPLATE = (
    "Generate {n} alternative phrasings of the user's question for semantic "
    "retrieval. Each variant should preserve intent but vary wording, "
    "synonyms, and specificity (e.g. one broader, one narrower). "
    "Write every variant in the SAME LANGUAGE and script as the user's "
    "question — never translate it into another language. Output one "
    "variant per line, no numbering, no quotes, no explanation. Do not "
    "repeat the original question."
)


async def expand_query(client: LLMClient, query: str, n: int) -> list[str]:
    query = (query or "").strip()
    if not query or n <= 0:
        return []
    try:
        resp = await client.complete(
            [{"role": "user", "content": query}],
            system=_SYSTEM_TEMPLATE.format(n=n),
        )
    except Exception:
        return []
    variants: list[str] = []
    seen: set[str] = {query.lower()}
    for line in (resp.content or "").splitlines():
        v = line.strip().lstrip("-*0123456789. ").strip('"').strip("'").strip()
        if not v or v.lower() in seen:
            continue
        seen.add(v.lower())
        variants.append(v)
        if len(variants) >= n:
            break
    return variants
