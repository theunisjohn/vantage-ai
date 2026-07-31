"""Embedding client adapters.

Mirrors :mod:`llm.base` but for the embedding side. The agent layer and RAG
ingestion both talk only to :class:`EmbeddingClient` — provider translation
stays here.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .base import LLMProviderError
from .openai_client import DEFAULT_BASE_URL as OPENAI_DEFAULT_BASE_URL


class OpenAIEmbeddingClient:
    def __init__(
        self,
        *,
        api_key: str | None,
        model: str,
        base_url: str | None = None,
        dimensions: int | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = (base_url or OPENAI_DEFAULT_BASE_URL).rstrip("/")
        self._dimensions = dimensions
        self._timeout = timeout

    @property
    def dimensions(self) -> int:
        if self._dimensions is None:
            raise LLMProviderError(
                "OpenAIEmbeddingClient.dimensions was accessed before a successful embed() call; "
                "set `dimensions` in the embedding provider config to avoid this."
            )
        return self._dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        headers: dict[str, str] = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        payload: dict[str, Any] = {"model": self._model, "input": texts}
        if self._dimensions is not None:
            payload["dimensions"] = self._dimensions
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/embeddings",
                headers=headers,
                json=payload,
            )
        if resp.status_code >= 400:
            raise LLMProviderError(
                f"OpenAI embedding error {resp.status_code}: {resp.text}"
            )
        data = resp.json()
        return [row["embedding"] for row in data.get("data", [])]


class OllamaEmbeddingClient:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        if not base_url:
            raise LLMProviderError("Ollama embedding requires base_url")
        # Tolerate the three URL shapes admins typically enter:
        #   http://host:11434           ← bare host (canonical for /api)
        #   http://host:11434/api       ← they pasted the native REST root
        #   http://host:11434/v1        ← they pasted the OpenAI-compat root
        # We always want the bare host because ``embed`` appends ``/api/...``.
        root = base_url.rstrip("/")
        for tail in ("/api", "/v1"):
            if root.endswith(tail):
                root = root[: -len(tail)]
                break
        self._base_url = root
        self._model = model
        self._api_key = api_key
        self._timeout = timeout
        self._dimensions: int | None = None

    @property
    def dimensions(self) -> int:
        if self._dimensions is None:
            raise LLMProviderError(
                "OllamaEmbeddingClient.dimensions not set; call embed() first."
            )
        return self._dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        headers = {"content-type": "application/json"}
        if self._api_key:
            headers["authorization"] = f"Bearer {self._api_key}"
        vectors: list[list[float]] = []
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for text in texts:
                resp = await client.post(
                    f"{self._base_url}/api/embeddings",
                    headers=headers,
                    json={"model": self._model, "prompt": text},
                )
                if resp.status_code >= 400:
                    raise LLMProviderError(
                        f"Ollama embedding error {resp.status_code}: {resp.text}"
                    )
                vectors.append(resp.json().get("embedding") or [])
        if vectors and self._dimensions is None:
            self._dimensions = len(vectors[0])
        return vectors


# Sentence-Transformers models known to ship well as a local, CPU-friendly
# default. all-MiniLM-L6-v2 is the canonical 384-dim small encoder.
LOCAL_EMBEDDING_MODELS = [
    "all-MiniLM-L6-v2",
    "all-MiniLM-L12-v2",
    "all-mpnet-base-v2",
    "paraphrase-multilingual-MiniLM-L12-v2",
]

DEFAULT_LOCAL_EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# Curated Hugging Face embedding (feature-extraction) models. HF's OpenAI-
# compatible /v1/models router lists only chat models — it can't enumerate
# embedders — so 'browse models' for HF embeddings serves this hand-picked
# list instead. Operators can still type any hub id manually. Dimensions in
# the trailing comment are Vantage-supported widths (see SUPPORTED_EMBEDDING_DIMS).
HUGGINGFACE_EMBEDDING_MODELS = [
    "sentence-transformers/all-MiniLM-L6-v2",            # 384
    "sentence-transformers/all-mpnet-base-v2",           # 768
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",  # 384
    "BAAI/bge-small-en-v1.5",                            # 384
    "BAAI/bge-base-en-v1.5",                             # 768
    "BAAI/bge-large-en-v1.5",                            # 1024
    "BAAI/bge-m3",                                       # 1024
    "intfloat/e5-base-v2",                               # 768
    "intfloat/e5-large-v2",                              # 1024
    "intfloat/multilingual-e5-large",                    # 1024
    "thenlper/gte-base",                                 # 768
    "thenlper/gte-large",                                # 1024
    "mixedbread-ai/mxbai-embed-large-v1",                # 1024
    "nomic-ai/nomic-embed-text-v1.5",                    # 768
]


class LocalSentenceTransformerEmbeddingClient:
    """In-process embeddings via ``sentence-transformers`` (no server).

    Loads a model such as ``all-MiniLM-L6-v2`` from the local Hugging Face
    cache (downloading once on first use) and runs encoding entirely on the
    host — no API key, no network at inference time. The model is loaded
    lazily on the first :meth:`embed` call and cached per (model, device) so
    repeated provider builds don't reload the weights. Encoding is blocking
    (Torch), so it runs in a thread to keep the event loop responsive.
    """

    # Cache loaded models across client instances; loading weights is slow.
    _model_cache: dict[tuple[str, str | None], Any] = {}

    def __init__(
        self,
        *,
        model: str,
        device: str | None = None,
        normalize: bool = True,
    ) -> None:
        if not model:
            raise LLMProviderError(
                "Local embedding provider requires config.model_name "
                f"(e.g. '{DEFAULT_LOCAL_EMBEDDING_MODEL}')"
            )
        self._model_name = model
        self._device = device
        self._normalize = normalize
        self._model: Any | None = None
        self._dimensions: int | None = None

    def _load(self) -> Any:
        cache_key = (self._model_name, self._device)
        cached = self._model_cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise LLMProviderError(
                "sentence-transformers is not installed; cannot use the local "
                "embedding provider. Install it with `poetry add sentence-transformers`."
            ) from exc
        try:
            model = SentenceTransformer(self._model_name, device=self._device)
        except Exception as exc:
            raise LLMProviderError(
                f"Failed to load local embedding model '{self._model_name}': {exc}"
            ) from exc
        self._model_cache[cache_key] = model
        return model

    @property
    def dimensions(self) -> int:
        if self._dimensions is None:
            model = self._load()
            dim = model.get_sentence_embedding_dimension()
            if not dim:
                raise LLMProviderError(
                    f"Could not determine embedding dimension for '{self._model_name}'."
                )
            self._dimensions = int(dim)
        return self._dimensions

    def _encode(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        vectors = model.encode(
            texts,
            normalize_embeddings=self._normalize,
            convert_to_numpy=True,
        )
        if self._dimensions is None and len(vectors):
            self._dimensions = int(vectors.shape[1])
        return [vec.tolist() for vec in vectors]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await asyncio.to_thread(self._encode, texts)
