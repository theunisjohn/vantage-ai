from __future__ import annotations

import httpx

from ..core.provider_secrets import inject_secrets
from ..orm.models.llm import EmbeddingProvider, LlmProvider
from .anthropic_client import AnthropicClient
from .azure_openai_client import AzureFoundryClient, AzureFoundryEmbeddingClient
from .base import EmbeddingClient, LLMClient, LLMProviderError
from .embeddings import (
    DEFAULT_LOCAL_EMBEDDING_MODEL,
    HUGGINGFACE_EMBEDDING_MODELS,
    LOCAL_EMBEDDING_MODELS,
    LocalSentenceTransformerEmbeddingClient,
    OllamaEmbeddingClient,
    OpenAIEmbeddingClient,
)
from .openai_client import OpenAIClient


from app.core.logger import get_logger
logger = get_logger("LLM/FACTORY")

_DEFAULT_HTTP_TIMEOUT = 60.0

# Providers whose wire format is OpenAI-compatible.
_OPENAI_COMPATIBLE = {
    "openai",
    "deepseek",
    "grok",
    "mistral",
    "huggingface",
    "ollama",
    "gemini",
    "cohere"
}

# Default OpenAI-compatible base URLs, used when the operator leaves the
# optional ``base_url`` config field blank. Without these, the OpenAI SDK
# silently defaults to ``https://api.openai.com/v1`` — so e.g. a Mistral key
# would be sent to OpenAI and 401. ``openai`` deliberately has no default (the
# SDK default is correct); Ollama is host-specific so it has no default either.
_DEFAULT_OPENAI_COMPATIBLE_BASE_URL = {
    "deepseek": "https://api.deepseek.com/v1",
    "grok": "https://api.x.ai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "huggingface": "https://router.huggingface.co/v1",
    # Gemini's OpenAI-compatibility layer. The completion/embedding clients
    # post here; model listing still uses the native API (?key=...) path.
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
}


def build_completion_client(
    provider: LlmProvider, *, timeout: float = _DEFAULT_HTTP_TIMEOUT,
) -> LLMClient:
    config = inject_secrets("llm_provider", provider.id, provider.provider, provider.config)

    key = provider.provider
    model = config.get("model_name")
    if key == "anthropic":
        if not model:
            raise LLMProviderError("Anthropic provider requires config.model_name")
        return AnthropicClient(
            api_key=config.get("api_key", ""),
            model=model,
            base_url=config.get("base_url"),
            timeout=timeout,
        )
    if key == "azure_openai":
        endpoint, deployment = _azure_foundry_target(config)
        return AzureFoundryClient(
            api_key=config.get("api_key", ""),
            endpoint=endpoint,
            model=deployment,
            api_version=config.get("api_version"),
            timeout=timeout,
        )
    if key in _OPENAI_COMPATIBLE:
        if not model:
            raise LLMProviderError(f"{key} provider requires config.model_name")
        return OpenAIClient(
            api_key=config.get("api_key"),
            model=model,
            base_url=_normalize_openai_base_url(key, config.get("base_url")),
            organization=config.get("organization"),
            project=config.get("project"),
            timeout=timeout,
        )
    raise LLMProviderError(f"No completion adapter registered for provider '{key}'")


def _azure_foundry_target(config: dict) -> tuple[str | None, str | None]:
    """Pull ``(endpoint, deployment)`` out of an ``azure_openai`` config.

    The registry now asks for ``base_url`` + ``model_name`` (matching every
    other provider, which also lets the pre-save model-lookup endpoint reach
    it — that path only forwards ``base_url``). ``endpoint`` and
    ``deployment_name`` are the keys the classic adapter used and are still
    accepted so provider rows saved before the Foundry switch keep working.
    """
    endpoint = config.get("base_url") or config.get("endpoint")
    deployment = config.get("model_name") or config.get("deployment_name")
    return endpoint, deployment


def _normalize_openai_base_url(key: str, raw: str | None) -> str | None:
    """Make sure an OpenAI-compatible base_url actually targets the
    ``/v1/chat/completions`` surface.

    Specifically for Ollama: admins commonly enter
    ``http://localhost:11434`` (the host root) or
    ``http://localhost:11434/api`` (the native REST root). Neither serves
    ``/chat/completions`` — the OpenAI-compat endpoints live under ``/v1``.
    We rewrite both to ``…/v1`` so :class:`OpenAIClient` posts to the right
    path. Non-Ollama OpenAI-compat providers (openai.com, deepseek, …)
    already accept whatever base_url the operator configured, so we leave
    them alone.
    """
    # No explicit base_url: fall back to the provider's default OpenAI-compat
    # endpoint so e.g. a Mistral key isn't sent to api.openai.com. ``openai``
    # has no entry here — the SDK default (api.openai.com) is what it wants.
    if not raw:
        return _DEFAULT_OPENAI_COMPATIBLE_BASE_URL.get(key)
    if key != "ollama":
        return raw
    url = raw.rstrip("/")
    if url.endswith("/v1"):
        return url
    if url.endswith("/api"):
        url = url[: -len("/api")]
    return f"{url}/v1"


def build_embedding_client(
    provider: EmbeddingProvider, *, timeout: float = _DEFAULT_HTTP_TIMEOUT,
) -> EmbeddingClient:
    config = inject_secrets(
        "embedding_provider", provider.id, provider.provider, provider.config
    )
    key = provider.provider

    if key == "local":
        # In-process sentence-transformers model (e.g. all-MiniLM-L6-v2).
        # Runs on the host with no API key or server.
        return LocalSentenceTransformerEmbeddingClient(
            model=config.get("model_name") or DEFAULT_LOCAL_EMBEDDING_MODEL,
            device=config.get("device"),
        )
    if key == "ollama":
        # OllamaEmbeddingClient hits the native ``/api/embeddings`` surface,
        # not the OpenAI-compat ``/v1/...``. Pass the operator-configured
        # base URL through; OllamaEmbeddingClient strips any trailing
        # ``/v1`` or ``/api`` itself.
        return OllamaEmbeddingClient(
            base_url=config.get("base_url"),
            model=config.get("model_name") or provider.name,
            api_key=config.get("api_key"),
            timeout=timeout,
        )
    if key == "azure_openai":
        endpoint, deployment = _azure_foundry_target(config)
        return AzureFoundryEmbeddingClient(
            api_key=config.get("api_key", ""),
            endpoint=endpoint,
            deployment=deployment or provider.name,
            api_version=config.get("api_version"),
            dimensions=config.get("dimensions"),
            timeout=timeout,
        )
    if key in _OPENAI_COMPATIBLE:
        return OpenAIEmbeddingClient(
            api_key=config.get("api_key"),
            model=config.get("model_name") or provider.name,
            base_url=_normalize_openai_base_url(key, config.get("base_url")),
            dimensions=config.get("dimensions"),
            timeout=timeout,
        )
    raise LLMProviderError(f"No embedding adapter registered for provider '{key}'")


_PROBE_TEXT = "vantage embedding dimension probe"


async def probe_embedding_dimension(
    provider: EmbeddingProvider, *, timeout: float = _DEFAULT_HTTP_TIMEOUT,
) -> int:
    """Embed a short probe string and return the model's output dimension.

    Works uniformly across every adapter (local / ollama / openai / azure):
    we measure the actual vector length rather than trusting a configured
    ``dimensions`` field, so a mis-set config can't mask the real width.

    Raises :class:`LLMProviderError` if the provider can't be reached or
    returns no vector — the caller turns that into a clear save-time error.
    """
    client = build_embedding_client(provider, timeout=timeout)
    vectors = await client.embed([_PROBE_TEXT])
    if not vectors or not vectors[0]:
        raise LLMProviderError(
            f"Embedding provider '{provider.provider}' returned no vector for the "
            "dimension probe; cannot determine its embedding dimension."
        )
    return len(vectors[0])


# ---------------------------------------------------------------------------
# Model listing (for the frontend's provider-configuration UI)
# ---------------------------------------------------------------------------

async def list_models_from_provider(
    provider: LlmProvider | EmbeddingProvider,
    *,
    type: str = "completion",
    timeout: float = _DEFAULT_HTTP_TIMEOUT,
) -> list[str]:
    """Return the model ids exposed by ``provider``.

    ``type`` is ``"completion"`` or ``"embedding"``. Providers that don't
    expose a model catalogue raise ``LLMProviderError``.
    """
    namespace = "embedding_provider" if isinstance(provider, EmbeddingProvider) else "llm_provider"
    config = inject_secrets(namespace, provider.id, provider.provider, provider.config)
    key = provider.provider

    if key == "local":
        # Curated list of local sentence-transformers models; the operator can
        # also type any hub id manually.
        if type != "embedding":
            return []
        return list(LOCAL_EMBEDDING_MODELS)

    if key == "anthropic":
        client = AnthropicClient(
            api_key=config.get("api_key", ""),
            model=config.get("model_name") or "",
            base_url=config.get("base_url"),
            timeout=timeout,
        )
        return await client.list_models(type=type)

    if key == "ollama":
        # Ollama exposes both a native /api/tags and an OpenAI-compatible
        # /v1/models. Prefer native since it's the canonical surface and
        # doesn't require the /v1 path prefix to be configured.
        base_url = (config.get("base_url") or "").rstrip("/")
        if not base_url:
            raise LLMProviderError("Ollama provider requires a 'base_url' config field")
        # Strip a trailing /v1 if users configured the OpenAI-compat path.
        if base_url.endswith("/v1"):
            base_url = base_url[: -len("/v1")]
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(f"{base_url}/api/tags")
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Ollama API error {resp.status_code}: {resp.text}"
            )
        names = [m.get("name") for m in resp.json().get("models", []) if m.get("name")]
        if type == "embedding":
            return [n for n in names if "embed" in n.lower()]
        return [n for n in names if "embed" not in n.lower()]

    if key == "huggingface" and type == "embedding":
        # HF's OpenAI-compatible /v1/models router lists chat models only, so
        # it can't enumerate embedders. Serve a curated list; the operator can
        # still type any hub id into the model field manually.
        return list(HUGGINGFACE_EMBEDDING_MODELS)

    if key == "gemini":
        # Gemini runs completions through its OpenAI-compat layer, but model
        # listing uses the native ?key= REST endpoint (the compat /models view
        # is incomplete). Delegate to the shared helper that already does this.
        from .helpers import list_llm_models

        return await list_llm_models(
            "gemini",
            type=type,
            api_key=config.get("api_key"),
            base_url=config.get("base_url"),
        )

    if key in _OPENAI_COMPATIBLE:
        client = OpenAIClient(
            api_key=config.get("api_key"),
            model=config.get("model_name") or "",
            base_url=_normalize_openai_base_url(key, config.get("base_url")),
            organization=config.get("organization"),
            project=config.get("project"),
            timeout=timeout,
        )
        return await client.list_models(type=type)

    if key == "azure_openai":
        # Foundry serves GET /openai/v1/models; the client falls back to the
        # configured deployment when a resource doesn't expose it.
        endpoint, deployment = _azure_foundry_target(config)
        if not endpoint:
            raise LLMProviderError(
                "Azure AI Foundry provider has no base_url configured."
            )
        client = AzureFoundryClient(
            api_key=config.get("api_key", ""),
            endpoint=endpoint,
            model=deployment or provider.name,
            api_version=config.get("api_version"),
            timeout=timeout,
        )
        return await client.list_models(type=type)

    raise LLMProviderError(f"No model-listing adapter registered for provider '{key}'")
