"""Helpers used by the provider-configuration UI.

These functions take *raw* config values (e.g. an API key the user just
typed) rather than a persisted :class:`LlmProvider`/`EmbeddingProvider`
row, so they can be invoked during create/edit before anything is saved.

The registry declares per-field ``lookup_function`` references like::

    "lookup_function": "list_llm_models('openai', type)"

The frontend reads this metadata only as a marker — when it sees
``field_type == "lookup"`` it calls a single generic endpoint with the
provider key and the llm type. This module is the backing implementation.
"""

from __future__ import annotations

import httpx

from ..core.logger import get_logger
from .anthropic_client import AnthropicClient
from .base import LLMProviderError
from .openai_client import OpenAIClient

logger = get_logger("LLM/HELPERS")

_DEFAULT_HTTP_TIMEOUT = 30.0

# Providers whose model-listing surface is OpenAI-compatible (GET /models).
_OPENAI_COMPATIBLE = {
    "openai",
    "deepseek",
    "grok",
    "mistral",
    "huggingface",
}


async def list_llm_models(
    provider: str,
    type: str = "completion",
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    organization: str | None = None,
    project: str | None = None,
    timeout: float = _DEFAULT_HTTP_TIMEOUT,
) -> list[str]:
    """Return the list of model ids exposed by ``provider``.

    Designed to be called from the create/edit provider UI: pass the API
    key (and any other connection-shaping values) the user has typed.
    Filters by ``type`` (``"completion"`` or ``"embedding"``).

    Raises :class:`LLMProviderError` for providers that have no model
    catalogue surface (Azure OpenAI), or when credentials are missing or
    rejected.
    """
    if type not in ("completion", "embedding"):
        raise LLMProviderError(
            f"type must be 'completion' or 'embedding', got '{type}'"
        )

    key = provider

    if key == "local":
        # Local sentence-transformers models run in-process; surface the
        # curated list so the UI can offer a dropdown (any hub id also works).
        from .embeddings import LOCAL_EMBEDDING_MODELS

        if type != "embedding":
            return []
        return list(LOCAL_EMBEDDING_MODELS)

    if key == "anthropic":
        if not api_key:
            raise LLMProviderError("Anthropic requires an api_key to list models")
        client = AnthropicClient(
            api_key=api_key,
            model="",
            base_url=base_url,
            timeout=timeout,
        )
        return await client.list_models(type=type)

    if key == "ollama":
        if not base_url:
            raise LLMProviderError("Ollama requires a base_url to list models")
        # Ollama exposes both a native /api/tags and an OpenAI-compatible
        # /v1/models. Prefer the native surface; strip a trailing /v1 if
        # the user has configured the OpenAI-compat path.
        url = base_url.rstrip("/")
        if url.endswith("/v1"):
            url = url[: -len("/v1")]
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{url}/api/tags")
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Ollama API error {resp.status_code}: {resp.text}"
            )
        names = [m.get("name") for m in resp.json().get("models", []) if m.get("name")]
        if type == "embedding":
            return [n for n in names if "embed" in n.lower()]
        return [n for n in names if "embed" not in n.lower()]

    if key == "huggingface" and type == "embedding":
        # HF's OpenAI-compatible /v1/models router lists chat models only and
        # can't enumerate embedders, so browse would always come back empty.
        # Serve a curated list; the operator can still type any hub id.
        from .embeddings import HUGGINGFACE_EMBEDDING_MODELS

        return list(HUGGINGFACE_EMBEDDING_MODELS)

    if key in _OPENAI_COMPATIBLE:
        # Normalise so a blank base_url falls back to the provider's default
        # endpoint (e.g. Mistral) instead of silently targeting api.openai.com.
        from .factory import _normalize_openai_base_url

        client = OpenAIClient(
            api_key=api_key,
            model="",
            base_url=_normalize_openai_base_url(key, base_url),
            organization=organization,
            project=project,
            timeout=timeout,
        )
        return await client.list_models(type=type)

    if key == "gemini":
        # Gemini's REST list endpoint isn't OpenAI-compatible — call it
        # directly. ``base_url`` lets users point at a proxy.
        if not api_key:
            raise LLMProviderError("Gemini requires an api_key to list models")
        url = (base_url or "https://generativelanguage.googleapis.com").rstrip("/")
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                f"{url}/v1beta/models",
                params={"key": api_key},
            )
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Gemini API error {resp.status_code}: {resp.text}"
            )
        models = resp.json().get("models", [])
        # Gemini reports supported generation methods per model; use that to
        # split completion vs embedding rather than name-sniffing.
        out: list[str] = []
        for m in models:
            name = m.get("name", "")
            if name.startswith("models/"):
                name = name[len("models/") :]
            if not name:
                continue
            methods = set(m.get("supportedGenerationMethods", []))
            if type == "embedding":
                if "embedContent" in methods or "embedText" in methods:
                    out.append(name)
            else:
                if "generateContent" in methods or "generateMessage" in methods:
                    out.append(name)
        return out

    if key == "cohere":
        if not api_key:
            raise LLMProviderError("Cohere requires an api_key to list models")
        url = (base_url or "https://api.cohere.com").rstrip("/")
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(
                f"{url}/v1/models",
                headers={"authorization": f"Bearer {api_key}"},
            )
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Cohere API error {resp.status_code}: {resp.text}"
            )
        models = resp.json().get("models", [])
        out = []
        for m in models:
            name = m.get("name")
            if not name:
                continue
            endpoints = set(m.get("endpoints", []))
            if type == "embedding":
                if "embed" in endpoints:
                    out.append(name)
            else:
                if "chat" in endpoints or "generate" in endpoints:
                    out.append(name)
        return out

    if key == "azure_openai":
        # Foundry's v1 surface exposes GET /openai/v1/models, so deployments
        # can be browsed straight from the create form. The endpoint arrives
        # as base_url — that is the only connection field this pre-save path
        # forwards, which is why the registry names it that way.
        if not base_url:
            raise LLMProviderError(
                "Azure AI Foundry requires an endpoint (base_url) to list "
                "deployments"
            )
        if not api_key:
            raise LLMProviderError(
                "Azure AI Foundry requires an api_key to list deployments"
            )
        from .azure_openai_client import AzureFoundryClient

        client = AzureFoundryClient(
            api_key=api_key,
            endpoint=base_url,
            timeout=timeout,
        )
        return await client.list_models(type=type)

    raise LLMProviderError(
        f"No model-listing adapter registered for provider '{key}'"
    )
