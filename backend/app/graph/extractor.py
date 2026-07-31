from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..core.logger import get_logger
from ..llm.base import LLMClient
from .prompts import build_system_prompt

logger = get_logger("GRAPH/EXTRACTOR")


@dataclass
class Entity:
    text: str
    type: str


@dataclass
class Relation:
    head: str
    label: str
    tail: str
    confidence: float


@dataclass
class ExtractionResult:
    entities: list[Entity] = field(default_factory=list)
    relations: list[Relation] = field(default_factory=list)


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


def _strip_json_fence(content: str) -> str:
    return _FENCE_RE.sub("", content).strip()


def _window_text(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    windows: list[str] = []
    i = 0
    while i < len(text):
        end = min(len(text), i + max_chars)
        # Prefer breaking on a paragraph/sentence boundary near the window end.
        if end < len(text):
            for sep in ("\n\n", "\n", ". "):
                cut = text.rfind(sep, i + max_chars // 2, end)
                if cut != -1:
                    end = cut + len(sep)
                    break
        windows.append(text[i:end])
        i = end
    return windows


def _parse_extraction_payload(
    content: str,
    *,
    allowed_relations: set[str] | None = None,
) -> ExtractionResult:
    stripped = _strip_json_fence(content)
    data = json.loads(stripped)
    if not isinstance(data, dict):
        raise json.JSONDecodeError("Expected JSON object", stripped, 0)
    entities_raw = data.get("entities") or []
    relations_raw = data.get("relations") or []
    entities = [
        Entity(text=str(e.get("text", "")).strip(), type=str(e.get("type", "")).strip().upper())
        for e in entities_raw
        if isinstance(e, dict) and e.get("text")
    ]
    relations: list[Relation] = []
    for r in relations_raw:
        if not (isinstance(r, dict) and r.get("head") and r.get("tail") and r.get("label")):
            continue
        label = str(r.get("label", "")).strip().upper()
        if allowed_relations is not None and label not in allowed_relations:
            logger.log(f"Dropping relation with disallowed label={label!r}")
            continue
        relations.append(
            Relation(
                head=str(r.get("head", "")).strip(),
                label=label,
                tail=str(r.get("tail", "")).strip(),
                confidence=float(r.get("confidence", 0.0)),
            )
        )
    return ExtractionResult(entities=entities, relations=relations)


async def _extract_one_window(
    text: str,
    llm: LLMClient,
    *,
    system_prompt: str,
    max_retries: int,
    allowed_relations: set[str] | None,
) -> ExtractionResult:
    messages: list[dict] = [{"role": "user", "content": text}]
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        response = await llm.complete(messages=messages, system=system_prompt)
        try:
            return _parse_extraction_payload(
                response.content, allowed_relations=allowed_relations,
            )
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            last_error = exc
            if attempt >= max_retries:
                break
            messages = [
                {"role": "user", "content": text},
                {"role": "assistant", "content": response.content},
                {
                    "role": "user",
                    "content": "Your previous output was not valid JSON. Return only the JSON object, no prose or fences.",
                },
            ]
    logger.log(f"Extraction failed after retries: {last_error!r}")
    return ExtractionResult()


async def extract_entities_and_relations(
    text: str,
    llm: LLMClient,
    *,
    entity_types: list[str],
    relation_types: list[str] | None = None,
    max_chars_per_window: int = 3500,
    max_retries: int = 2,
) -> ExtractionResult:
    if not text or not text.strip():
        return ExtractionResult()
    system_prompt = build_system_prompt(entity_types, relation_types)
    allowed_relations: set[str] | None = (
        {r.strip().upper() for r in relation_types if r.strip()}
        if relation_types
        else None
    )
    windows = _window_text(text, max_chars_per_window)
    merged = ExtractionResult()
    seen_entities: set[tuple[str, str]] = set()
    for window in windows:
        result = await _extract_one_window(
            window,
            llm,
            system_prompt=system_prompt,
            max_retries=max_retries,
            allowed_relations=allowed_relations,
        )
        for e in result.entities:
            key = (e.text.lower(), e.type)
            if key not in seen_entities:
                seen_entities.add(key)
                merged.entities.append(e)
        merged.relations.extend(result.relations)
    return merged
