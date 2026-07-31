NER_SYSTEM_PROMPT = """You are an information extraction engine. Given a text passage, return ONLY a single JSON object with this exact shape:

{
  "entities":  [{"text": str, "type": <one of ALLOWED_TYPES>}],
  "relations": [{"head": str, "label": <one of ALLOWED_RELATIONS>, "tail": str, "confidence": float}]
}

Rules:
- Every "head" and "tail" MUST appear verbatim in entities[].text.
- "label" is an UPPER_SNAKE_CASE predicate.
- {relations_rule}
- confidence is a float in [0, 1].
- Do not emit prose, markdown, or code fences. Return only the JSON object.
- If no entities or relations are present, return {"entities": [], "relations": []}.

ALLOWED_TYPES = {allowed_types}
ALLOWED_RELATIONS = {allowed_relations}
"""


# Query-time NER. The passage-oriented NER_SYSTEM_PROMPT above is tuned for
# *ingestion* — extracting entities described in a document. Applied to a short
# user question ("find anything on Zenith Supplies") it returns nothing,
# because the entity isn't being *described*, it's being *asked about*. This
# prompt instead pulls the named entities the user is referring to, regardless
# of question phrasing.
QUERY_NER_SYSTEM_PROMPT = """You extract the named entities a user is asking about from their question, for looking them up in a knowledge graph.

Return ONLY a single JSON object: {"entities": [{"text": str, "type": <one of ALLOWED_TYPES>}]}

Rules:
- Extract every specific named entity the user mentions — companies, people, products, customers, suppliers, orders, ids — even when the question is phrased as a request ("find anything on X", "tell me about X", "what about X", "show X").
- "text" MUST be the entity name exactly as it appears in the question (e.g. "Zenith Supplies"), without surrounding words like "find" or "about".
- "type" is the best-fitting label from ALLOWED_TYPES. If none fits well, use the closest one.
- Ignore generic words that aren't a specific named entity (e.g. "supplier", "everything", "documents").
- Do not emit prose, markdown, or code fences. Return only the JSON object.
- If the question names no specific entity, return {"entities": []}.

ALLOWED_TYPES = {allowed_types}
"""


def build_query_ner_prompt(allowed_types: list[str]) -> str:
    """System prompt for extracting entity *mentions from a user query* (as
    opposed to a document passage). See QUERY_NER_SYSTEM_PROMPT."""
    return QUERY_NER_SYSTEM_PROMPT.replace(
        "{allowed_types}", ", ".join(allowed_types)
    )


def build_system_prompt(
    allowed_types: list[str],
    allowed_relations: list[str] | None = None,
) -> str:
    relations = allowed_relations or []
    if relations:
        relations_rule = (
            'The "label" MUST be one of ALLOWED_RELATIONS. '
            "Drop any relation whose predicate would not appear in that list."
        )
        relations_repr = ", ".join(relations)
    else:
        relations_rule = (
            'The "label" may be any UPPER_SNAKE_CASE predicate '
            "(e.g., WORKS_FOR, LOCATED_IN, FOUNDED_BY, OWNS, MENTIONS)."
        )
        relations_repr = "<unrestricted>"
    return (
        NER_SYSTEM_PROMPT
        .replace("{allowed_types}", ", ".join(allowed_types))
        .replace("{allowed_relations}", relations_repr)
        .replace("{relations_rule}", relations_rule)
    )
