"""Provider-agnostic LLM interfaces.

The agent loop only ever talks to :class:`LLMClient` / :class:`EmbeddingClient`.
Concrete provider adapters translate the normalised dict-shaped messages +
tools into provider-specific wire formats and normalise the response back.

Normalised message shape::

    {
        "role": "system" | "user" | "assistant" | "tool",
        "content": str,
        "tool_calls": [{"id": str, "name": str, "arguments": dict}] | None,
        "tool_call_id": str | None,      # only for role == "tool"
        "tool_name": str | None,         # only for role == "tool"
    }

Normalised tool shape::

    {"name": str, "description": str, "parameters": <JSON Schema dict>}
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

# OpenAI/Azure reasoning models (o-series, GPT-5) reject the Chat Completions
# ``max_tokens`` parameter and require ``max_completion_tokens`` instead. Older
# models only accept ``max_tokens``. Detection is by model / deployment name —
# matches ``o1``/``o3``/``o4``…, the ``gpt-5`` family, or an explicit
# ``reasoning`` tag; ``gpt-4o`` and embeddings names deliberately don't match.
_REASONING_MODEL_RE = re.compile(r"(?:^|[-_/])o[1-9]|gpt-?5|reasoning", re.IGNORECASE)


def is_reasoning_model(model: str) -> bool:
    """Heuristic name check for reasoning models. On Azure the deployment name
    is operator-chosen, so a non-standard name may go undetected — rename such
    deployments to include the base model name, or extend the pattern above."""
    return bool(_REASONING_MODEL_RE.search(model or ""))


# Sampling params reasoning models reject (they only allow the defaults).
_REASONING_UNSUPPORTED_PARAMS = ("temperature", "top_p")


def adapt_payload_for_model(payload: dict[str, Any], model: str) -> None:
    """In-place Chat Completions payload fixups for OpenAI/Azure reasoning
    models (o-series, GPT-5). They 400 on the legacy ``max_tokens`` key (renamed
    to ``max_completion_tokens``) and on non-default sampling params
    (``temperature``/``top_p``, which are dropped). No-op for every other model.
    Call after merging ``GenerationParams`` into the payload."""
    if not is_reasoning_model(model):
        return
    if "max_tokens" in payload:
        payload["max_completion_tokens"] = payload.pop("max_tokens")
    for key in _REASONING_UNSUPPORTED_PARAMS:
        payload.pop(key, None)


@dataclass
class GenerationParams:
    """Optional sampling parameters for a completion call.

    ``None`` fields are omitted from the wire payload so the provider's own
    defaults keep applying. ``seed`` only exists in the OpenAI/Azure API;
    adapters without support ignore it.
    """

    temperature: float | None = None
    top_p: float | None = None
    seed: int | None = None
    max_tokens: int | None = None

    def to_openai(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.temperature is not None:
            out["temperature"] = self.temperature
        if self.top_p is not None:
            out["top_p"] = self.top_p
        if self.seed is not None:
            out["seed"] = self.seed
        if self.max_tokens is not None:
            out["max_tokens"] = self.max_tokens
        return out

    def to_anthropic(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.temperature is not None:
            # Anthropic's range is 0–1 (OpenAI's is 0–2); clamp rather than
            # erroring so one workspace setting works across providers.
            out["temperature"] = min(float(self.temperature), 1.0)
        if self.top_p is not None:
            out["top_p"] = self.top_p
        if self.max_tokens is not None:
            out["max_tokens"] = self.max_tokens
        return out


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    # "tool_calls" (more work to do), "end_turn" (final answer), "length",
    # or "error" (adapter-specific failure translated into this).
    finish_reason: str = "end_turn"
    raw: dict[str, Any] | None = None


class LLMClient(Protocol):
    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
        system: str | None = None,
        generation: GenerationParams | None = None,
    ) -> LLMResponse: ...


class EmbeddingClient(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
    @property
    def dimensions(self) -> int: ...


class LLMProviderError(RuntimeError):
    pass
