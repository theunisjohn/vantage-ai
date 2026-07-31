"""Anthropic Messages API adapter.

Handles the translation between our normalised message shape (see
``llm/base.py``) and Anthropic's ``messages`` API with ``tool_use`` /
``tool_result`` content blocks.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from .base import GenerationParams, LLMProviderError, LLMResponse, ToolCall

DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MAX_TOKENS = 4096


class AnthropicClient:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str | None = None,
        timeout: float = 60.0,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        if not api_key:
            raise LLMProviderError("Anthropic api_key is required")
        self._api_key = api_key
        self._model = model
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._timeout = timeout
        self._max_tokens = max_tokens

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: str = "auto",
        system: str | None = None,
        generation: GenerationParams | None = None,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": _to_anthropic_messages(messages),
        }
        if generation:
            payload.update(generation.to_anthropic())
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [_to_anthropic_tool(t) for t in tools]
            if tool_choice == "auto":
                payload["tool_choice"] = {"type": "auto"}
            elif tool_choice == "required":
                payload["tool_choice"] = {"type": "any"}
            elif tool_choice == "none":
                payload["tool_choice"] = {"type": "none"}

        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": DEFAULT_ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/v1/messages",
                headers=headers,
                json=payload,
            )
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Anthropic API error {resp.status_code}: {resp.text}"
            )
        data = resp.json()
        return _from_anthropic_response(data)

    async def complete_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None = None,
        generation: GenerationParams | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream text tokens for a single (tool-free) synthesis call."""
        payload: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": _to_anthropic_messages(messages),
            "stream": True,
        }
        if generation:
            payload.update(generation.to_anthropic())
        if system:
            payload["system"] = system

        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": DEFAULT_ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            async with client.stream(
                "POST",
                f"{self._base_url}/v1/messages",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise LLMProviderError(
                        f"Anthropic API error {resp.status_code}: {body.decode()}"
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    try:
                        chunk = json.loads(data)
                        if chunk.get("type") == "content_block_delta":
                            delta = chunk.get("delta", {})
                            if delta.get("type") == "text_delta":
                                text = delta.get("text") or ""
                                if text:
                                    yield text
                    except (KeyError, json.JSONDecodeError):
                        continue

    async def list_models(self, *, type: str = "completion") -> list[str]:
        """List models exposed by this Anthropic account.

        Anthropic currently only serves chat/completion models, so the ``type``
        argument is accepted for interface symmetry but ``"embedding"`` always
        returns an empty list.
        """
        if type == "embedding":
            return []
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": DEFAULT_ANTHROPIC_VERSION,
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(f"{self._base_url}/v1/models", headers=headers)
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Anthropic API error {resp.status_code}: {resp.text}"
            )
        data = resp.json()
        return [m["id"] for m in data.get("data", []) if m.get("id")]


# ---------------------------------------------------------------------------
# Translation helpers
# ---------------------------------------------------------------------------

def _to_anthropic_tool(tool: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": tool["name"],
        "description": tool.get("description", ""),
        "input_schema": tool.get("parameters") or {"type": "object", "properties": {}},
    }


def _user_content_to_anthropic(content: Any) -> Any:
    """Plain strings pass through; multimodal part lists (see
    app.agent.attachments) map onto Anthropic content blocks with base64
    image sources."""
    if not isinstance(content, list):
        return content
    blocks: list[dict[str, Any]] = []
    for p in content:
        if p.get("type") == "image":
            blocks.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": p["mime"],
                    "data": p["data"],
                },
            })
        else:
            blocks.append({"type": "text", "text": p.get("text", "")})
    return blocks


def _to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse normalised messages into Anthropic message blocks.

    Adjacent tool results are merged into a single ``user`` message with
    multiple ``tool_result`` blocks, matching Anthropic's expected shape.
    """
    out: list[dict[str, Any]] = []
    pending_tool_results: list[dict[str, Any]] = []

    def flush_tool_results() -> None:
        if pending_tool_results:
            out.append({"role": "user", "content": list(pending_tool_results)})
            pending_tool_results.clear()

    for m in messages:
        role = m["role"]
        if role == "system":
            # System messages go to the ``system`` field, not into messages.
            continue
        if role == "tool":
            pending_tool_results.append({
                "type": "tool_result",
                "tool_use_id": m["tool_call_id"],
                "content": m.get("content", ""),
            })
            continue

        flush_tool_results()

        if role == "user":
            out.append({"role": "user", "content": _user_content_to_anthropic(m.get("content", ""))})
        elif role == "assistant":
            blocks: list[dict[str, Any]] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls") or []:
                blocks.append({
                    "type": "tool_use",
                    "id": tc["id"],
                    "name": tc["name"],
                    "input": tc.get("arguments", {}),
                })
            out.append({"role": "assistant", "content": blocks or ""})
        else:
            raise LLMProviderError(f"Unsupported role for Anthropic: {role}")

    flush_tool_results()
    return out


def _from_anthropic_response(data: dict[str, Any]) -> LLMResponse:
    text_parts: list[str] = []
    tool_calls: list[ToolCall] = []
    for block in data.get("content", []):
        btype = block.get("type")
        if btype == "text":
            text_parts.append(block.get("text", ""))
        elif btype == "tool_use":
            arguments = block.get("input") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except Exception:
                    arguments = {"_raw": arguments}
            tool_calls.append(ToolCall(
                id=block.get("id", ""),
                name=block.get("name", ""),
                arguments=arguments,
            ))

    stop_reason = data.get("stop_reason") or "end_turn"
    finish = "tool_calls" if stop_reason == "tool_use" else stop_reason
    return LLMResponse(
        content="".join(text_parts),
        tool_calls=tool_calls,
        finish_reason=finish,
        raw=data,
    )
