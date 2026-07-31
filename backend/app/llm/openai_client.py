from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx

from .base import (
    GenerationParams,
    LLMProviderError,
    LLMResponse,
    ToolCall,
    adapt_payload_for_model,
)

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class OpenAIClient:
    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        base_url: str | None = None,
        organization: str | None = None,
        project: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._organization = organization
        self._project = project
        self._timeout = timeout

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
            "messages": _to_openai_messages(messages, system=system),
        }
        if generation:
            payload.update(generation.to_openai())
        adapt_payload_for_model(payload, self._model)
        if tools:
            payload["tools"] = [_to_openai_tool(t) for t in tools]
            payload["tool_choice"] = tool_choice

        headers: dict[str, str] = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        if self._organization:
            headers["openai-organization"] = self._organization
        if self._project:
            headers["openai-project"] = self._project

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"OpenAI-compatible API error {resp.status_code}: {resp.text}"
            )
        return _from_openai_response(resp.json())

    async def complete_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str | None = None,
        generation: GenerationParams | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream text tokens for a single (tool-free) synthesis call.
        Yields each text delta as it arrives from the SSE stream."""
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": _to_openai_messages(messages, system=system),
            "stream": True,
        }
        if generation:
            payload.update(generation.to_openai())
        adapt_payload_for_model(payload, self._model)
        headers: dict[str, str] = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        if self._organization:
            headers["openai-organization"] = self._organization
        if self._project:
            headers["openai-project"] = self._project

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            async with client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                headers=headers,
                json=payload,
            ) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise LLMProviderError(
                        f"OpenAI-compatible API error {resp.status_code}: {body.decode()}"
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                        delta = chunk["choices"][0]["delta"].get("content") or ""
                        if delta:
                            yield delta
                    except (KeyError, IndexError, json.JSONDecodeError):
                        continue

    async def list_models(self, *, type: str = "completion") -> list[str]:
        """List models exposed at ``{base_url}/models``.

        Filters by name: ids containing ``"embed"`` are returned for
        ``type="embedding"``, everything else for ``type="completion"``.
        """
        headers: dict[str, str] = {}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        if self._organization:
            headers["openai-organization"] = self._organization
        if self._project:
            headers["openai-project"] = self._project

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(f"{self._base_url}/models", headers=headers)
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"OpenAI-compatible API error {resp.status_code}: {resp.text}"
            )
        data = resp.json()
        # De-duplicate while preserving order — some providers (e.g. Mistral)
        # list the same model id more than once.
        ids = list(dict.fromkeys(
            m["id"] for m in data.get("data", []) if m.get("id")
        ))
        if type == "embedding":
            return [i for i in ids if "embed" in i.lower()]
        return [i for i in ids if "embed" not in i.lower()]


# ---------------------------------------------------------------------------
# Translation helpers
# ---------------------------------------------------------------------------

def _to_openai_tool(tool: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": tool.get("parameters") or {"type": "object", "properties": {}},
        },
    }


def _user_content_to_openai(content: Any) -> Any:
    """Translate normalised user content into OpenAI wire format.

    Plain strings pass through. Multimodal turns arrive as a list of parts
    (``{"type": "text", "text"}`` / ``{"type": "image", "mime", "data"}``,
    see app.agent.attachments) and map onto OpenAI content parts with
    base64 data URLs."""
    if not isinstance(content, list):
        return content
    parts: list[dict[str, Any]] = []
    for p in content:
        if p.get("type") == "image":
            parts.append({
                "type": "image_url",
                "image_url": {"url": f"data:{p['mime']};base64,{p['data']}"},
            })
        else:
            parts.append({"type": "text", "text": p.get("text", "")})
    return parts


def _to_openai_messages(
    messages: list[dict[str, Any]],
    *,
    system: str | None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if system:
        out.append({"role": "system", "content": system})
    for m in messages:
        role = m["role"]
        if role == "system":
            out.append({"role": "system", "content": m.get("content", "")})
        elif role == "user":
            out.append({"role": "user", "content": _user_content_to_openai(m.get("content", ""))})
        elif role == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("content", "") or None}
            if m.get("tool_calls"):
                msg["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc.get("arguments") or {}),
                        },
                    }
                    for tc in m["tool_calls"]
                ]
            out.append(msg)
        elif role == "tool":
            out.append({
                "role": "tool",
                "tool_call_id": m["tool_call_id"],
                "content": m.get("content", ""),
            })
        else:
            raise LLMProviderError(f"Unsupported role for OpenAI: {role}")
    return out


def _from_openai_response(data: dict[str, Any]) -> LLMResponse:
    choice = (data.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    content = message.get("content") or ""
    tool_calls: list[ToolCall] = []
    for tc in message.get("tool_calls") or []:
        fn = tc.get("function") or {}
        args_raw = fn.get("arguments") or "{}"
        try:
            arguments = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
        except Exception:
            arguments = {"_raw": args_raw}
        tool_calls.append(ToolCall(
            id=tc.get("id", ""),
            name=fn.get("name", ""),
            arguments=arguments if isinstance(arguments, dict) else {"_raw": arguments},
        ))

    finish = choice.get("finish_reason") or "stop"
    if tool_calls and finish == "tool_calls":
        finish_reason = "tool_calls"
    elif finish == "stop":
        finish_reason = "end_turn"
    else:
        finish_reason = finish
    return LLMResponse(
        content=content,
        tool_calls=tool_calls,
        finish_reason=finish_reason,
        raw=data,
    )
