"""Tokenizer lookup for chunking strategies that need token-level windows.

``get_tokenizer_for(provider)`` maps an ``EmbeddingProvider`` to a thin
tokenizer facade. OpenAI / Azure-OpenAI get ``tiktoken`` (falling back to
``cl100k_base`` when the model name is unknown); HF / Ollama get
``transformers.AutoTokenizer`` via a lazy import; everything else falls
back to ``cl100k_base`` as a generic tokenizer.
"""

from __future__ import annotations

from typing import Protocol

from ..orm.models.llm import EmbeddingProvider


class Tokenizer(Protocol):
    def encode(self, text: str) -> list[int]: ...
    def decode(self, ids: list[int]) -> str: ...


class _TiktokenAdapter:
    def __init__(self, enc) -> None:
        self._enc = enc

    def encode(self, text: str) -> list[int]:
        return self._enc.encode(text)

    def decode(self, ids: list[int]) -> str:
        return self._enc.decode(ids)


class _HFAdapter:
    def __init__(self, tok) -> None:
        self._tok = tok

    def encode(self, text: str) -> list[int]:
        return self._tok.encode(text, add_special_tokens=False)

    def decode(self, ids: list[int]) -> str:
        return self._tok.decode(ids, skip_special_tokens=True)


_OPENAI_LIKE = {"openai", "azure_openai"}
_HF_LIKE = {"huggingface", "ollama"}


def get_tokenizer_for(provider: EmbeddingProvider) -> Tokenizer:
    key = provider.provider
    model = (provider.config or {}).get("model_name") or provider.name

    if key in _OPENAI_LIKE:
        import tiktoken

        try:
            return _TiktokenAdapter(tiktoken.encoding_for_model(model))
        except KeyError:
            return _TiktokenAdapter(tiktoken.get_encoding("cl100k_base"))

    if key in _HF_LIKE:
        from transformers import AutoTokenizer  # lazy

        return _HFAdapter(AutoTokenizer.from_pretrained(model))

    import tiktoken

    return _TiktokenAdapter(tiktoken.get_encoding("cl100k_base"))
