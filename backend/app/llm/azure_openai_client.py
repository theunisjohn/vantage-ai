"""Azure AI Foundry adapter.

Targets the OpenAI-compatible ``/openai/v1`` surface that every Foundry
resource exposes::

    POST {resource}/openai/v1/chat/completions   {"model": "<deployment>", ...}
    POST {resource}/openai/v1/embeddings         {"model": "<deployment>", ...}
    GET  {resource}/openai/v1/models

The model/deployment name travels in the request *body*, not the URL. That
is the whole difference from the retired classic route
(``/openai/deployments/{name}/chat/completions``), which this module no
longer speaks — a Foundry resource answers 404 there for anything that
isn't a legacy Azure OpenAI deployment.

We deliberately do not use ``AzureOpenAI`` from the ``openai`` SDK: it
rewrites every chat/embedding path to ``/deployments/{model}/…`` unless the
base URL already contains ``/deployments``, so it cannot address the v1
surface at all. Plain httpx means the URL we build is the URL we send.

Auth is API-key based; Entra ID / managed-identity tokens are not wired up.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from .base import (
    GenerationParams,
    LLMProviderError,
    LLMResponse,
    ToolCall,
    adapt_payload_for_model,
)

# Foundry's v1 surface: "preview" selects the preview feature set, a dated
# value (e.g. "2025-04-01-preview") pins one, and an empty value drops the
# query param entirely to get GA behaviour.
DEFAULT_API_VERSION = "preview"

# Azure accepts an unset max_tokens, but we keep an explicit fallback so a
# workspace with no `generation.max_tokens` still gets a bounded response.
# Overridden per-request by GenerationParams.to_openai() when configured.
DEFAULT_MAX_TOKENS = 4096

_V1_SUFFIX = "/openai/v1"

from app.core.logger import get_logger
logger = get_logger("LLM/AZURE_FOUNDRY_CLIENT")


def normalise_foundry_base_url(endpoint: str) -> str:
    """Reduce any Foundry endpoint an operator might paste to the v1 base.

    All of these land on ``https://<resource>.services.ai.azure.com/openai/v1``:

    * ``https://<resource>.services.ai.azure.com``            (resource root)
    * ``https://<resource>.services.ai.azure.com/openai/v1/`` (already v1)
    * ``https://<resource>.services.ai.azure.com/models``     (inference route)
    * ``https://<resource>.services.ai.azure.com/api/projects/<project>``
      (Foundry *project* endpoint — agents-SDK scoped, not an inference URL)

    A classic ``https://<resource>.openai.azure.com`` host is normalised the
    same way; Azure OpenAI resources serve the v1 surface too, so pointing an
    older resource at this adapter still works.
    """
    parts = urlsplit(endpoint.strip())
    if not parts.scheme or not parts.netloc:
        # Bare host or junk — hand it back trimmed and let the request's error
        # path surface something the operator can act on.
        return endpoint.strip().rstrip("/")
    return urlunsplit((parts.scheme, parts.netloc, _V1_SUFFIX, "", ""))


def normalise_api_version(raw: str | None) -> str | None:
    """Keep only api-versions the v1 surface understands.

    v1 takes ``preview`` (or a dated preview such as ``2025-04-01-preview``);
    an explicitly empty value means GA. The classic dated versions
    (``2024-10-21``, ``2025-01-01``) belong to the retired
    ``/openai/deployments`` route and are rejected here, so provider rows
    carrying one from the old adapter roll forward to ``preview`` instead of
    failing every request.
    """
    if raw is None:
        return DEFAULT_API_VERSION
    value = raw.strip()
    if not value:
        return None
    if value == "preview" or value.endswith("-preview"):
        return value
    logger.log(
        f"ignoring classic api_version '{value}'; the Foundry v1 surface only "
        f"accepts 'preview' or a dated preview — using '{DEFAULT_API_VERSION}'"
    )
    return DEFAULT_API_VERSION


def _auth_headers(api_key: str) -> dict[str, str]:
    """Both header styles Azure honours.

    The v1 surface documents the API key as a bearer token (that is what makes
    the stock OpenAI client work against it), while resource-level gateways
    and APIM fronts still key off ``api-key``. Sending both means one config
    works regardless of which one the resource in front of us checks.
    """
    return {"api-key": api_key, "authorization": f"Bearer {api_key}"}


def _query(api_version: str | None) -> dict[str, str]:
    return {"api-version": api_version} if api_version else {}


def _raise_for_status(resp: httpx.Response, prefix: str) -> None:
    if resp.status_code < 400:
        return
    hint = ""
    if resp.status_code == 404:
        # The overwhelmingly common cause, and invisible from the body Azure
        # returns ({"error": {"code": "404", "message": "Resource not found"}}).
        hint = (
            " — check that the deployment name exists on this resource and "
            "that the endpoint is the resource host (the adapter appends "
            f"{_V1_SUFFIX} itself)"
        )
    raise LLMProviderError(
        f"{prefix} {resp.status_code}: {resp.text}{hint}"
    )


class AzureFoundryClient:
    """Chat completions against a Foundry deployment.

    ``model`` is the *deployment* name as it appears in the Foundry portal,
    which for OpenAI models usually — but not always — matches the base model
    name. Non-OpenAI Foundry models (Llama, Mistral, DeepSeek, Grok, Phi …)
    are addressed exactly the same way on this surface.
    """

    def __init__(
        self,
        *,
        api_key: str,
        endpoint: str,
        model: str = "",
        api_version: str | None = DEFAULT_API_VERSION,
        timeout: float = 60.0,
    ) -> None:
        # ``model`` is optional so the provider-configuration UI can browse
        # deployments before one has been picked; complete() enforces it.
        if not api_key:
            raise LLMProviderError("Azure AI Foundry api_key is required")
        if not endpoint:
            raise LLMProviderError("Azure AI Foundry endpoint is required")

        self._api_key = api_key
        self._base_url = normalise_foundry_base_url(endpoint)
        self._model = model
        self._api_version = normalise_api_version(api_version)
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
        if not self._model:
            raise LLMProviderError("Azure AI Foundry deployment name is required")
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": _to_openai_messages(messages, system=system),
            "max_tokens": DEFAULT_MAX_TOKENS,
        }
        if generation:
            payload.update(generation.to_openai())
        adapt_payload_for_model(payload, self._model)
        if tools:
            payload["tools"] = [_to_openai_tool(t) for t in tools]
            payload["tool_choice"] = tool_choice

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers={**_auth_headers(self._api_key),
                             "content-type": "application/json"},
                    params=_query(self._api_version),
                    json=payload,
                )
        except httpx.HTTPError as e:
            raise LLMProviderError(f"Azure AI Foundry request failed: {e}") from e
        _raise_for_status(resp, "Azure AI Foundry API error")

        response = _from_openai_response(resp.json())
        if response.tool_calls:
            for tc in response.tool_calls:
                logger.log(f"tool_call: {tc.name}({tc.arguments})")
        return response

    async def list_models(self, *, type: str = "completion") -> list[str]:
        """Deployments on the resource, via ``GET /openai/v1/models``.

        Falls back to the configured deployment when the resource doesn't
        serve the catalogue (an APIM front exposing only the inference paths,
        say) — a failed browse must not hide a provider that answers requests
        fine. With no deployment configured yet there is nothing to fall back
        to, so the error propagates and the UI can show it.
        """
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(
                    f"{self._base_url}/models",
                    headers=_auth_headers(self._api_key),
                    params=_query(self._api_version),
                )
            _raise_for_status(resp, "Azure AI Foundry API error")
            data = resp.json()
        except (httpx.HTTPError, LLMProviderError, ValueError) as e:
            if not self._model:
                raise LLMProviderError(
                    f"Azure AI Foundry could not list deployments: {e}"
                ) from e
            logger.log(f"list_models failed, falling back to configured deployment: {e}")
            return [self._model] if type == "completion" else []

        ids = list(dict.fromkeys(
            m["id"] for m in data.get("data", []) if m.get("id")
        ))
        if type == "embedding":
            return [i for i in ids if "embed" in i.lower()]
        return [i for i in ids if "embed" not in i.lower()]


class AzureFoundryEmbeddingClient:
    """Embeddings against a Foundry deployment."""

    def __init__(
        self,
        *,
        api_key: str,
        endpoint: str,
        deployment: str,
        api_version: str | None = DEFAULT_API_VERSION,
        dimensions: int | None = None,
        timeout: float = 60.0,
    ) -> None:
        if not api_key:
            raise LLMProviderError("Azure AI Foundry api_key is required")
        if not endpoint:
            raise LLMProviderError("Azure AI Foundry endpoint is required")
        if not deployment:
            raise LLMProviderError(
                "Azure AI Foundry embedding deployment name is required"
            )

        self._api_key = api_key
        self._base_url = normalise_foundry_base_url(endpoint)
        self._deployment = deployment
        self._api_version = normalise_api_version(api_version)
        self._dimensions = dimensions
        self._timeout = timeout
        # Fixed-dimension models (e.g. text-embedding-ada-002) reject the
        # `dimensions` request param; flipped off on first such rejection.
        self._send_dimensions = dimensions is not None

    @property
    def dimensions(self) -> int:
        if self._dimensions is None:
            raise LLMProviderError(
                "AzureFoundryEmbeddingClient.dimensions not set; "
                "set `dimensions` in the embedding provider config."
            )
        return self._dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        payload: dict[str, Any] = {"model": self._deployment, "input": texts}
        if self._send_dimensions:
            payload["dimensions"] = self._dimensions

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/embeddings",
                    headers={**_auth_headers(self._api_key),
                             "content-type": "application/json"},
                    params=_query(self._api_version),
                    json=payload,
                )
        except httpx.HTTPError as e:
            raise LLMProviderError(
                f"Azure AI Foundry embedding request failed: {e}"
            ) from e

        if (
            self._send_dimensions
            and resp.status_code >= 400
            and "does not support specifying dimensions" in resp.text
        ):
            self._send_dimensions = False
            return await self.embed(texts)
        _raise_for_status(resp, "Azure AI Foundry embedding error")

        return [row["embedding"] for row in resp.json().get("data", [])]


# ---------------------------------------------------------------------------
# Translation helpers (mirror of openai_client.py, kept local to avoid a
# cross-module import cycle while the OpenAI httpx client stays private-ish)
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
    """Plain strings pass through; multimodal part lists (see
    app.agent.attachments) map onto OpenAI content parts with data URLs."""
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
            has_tool_calls = bool(m.get("tool_calls"))
            content = m.get("content") or ""
            # OpenAI/Azure: content may be null ONLY when tool_calls is present;
            # otherwise it must be a string.
            msg: dict[str, Any] = {
                "role": "assistant",
                "content": (content if content else (None if has_tool_calls else "")),
            }
            if has_tool_calls:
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
            raise LLMProviderError(f"Unsupported role for Azure AI Foundry: {role}")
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
