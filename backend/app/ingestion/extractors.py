"""Pluggable text-extraction strategy for the ingestion fetchers.

A fetcher knows how to pull bytes from a connector; an :class:`Extractor`
turns those bytes into an :class:`ExtractResult`. Today every ingestion
(rag and graph, standalone or combo) uses the rag extractor — graph
consumes ``full_text`` from the same prepared Documents that rag chunks.

The protocol is kept pluggable so a future layout-aware extractor can be
slotted in by adding a registry entry; selection happens in
:func:`select_extractor`.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Protocol

from ..rag.extractors import (
    extract,
    extract_html_clean,
)
from ..rag.metadata import ExtractResult


class Extractor(Protocol):
    name: str

    def from_path(self, path: Path) -> ExtractResult: ...
    def from_bytes(self, name: str, data: bytes) -> ExtractResult: ...
    def from_html(self, html: str) -> ExtractResult: ...


class RagExtractor:
    name = "rag_extractors"

    def from_path(self, path: Path) -> ExtractResult:
        return extract(path)

    def from_bytes(self, name: str, data: bytes) -> ExtractResult:
        suffix = Path(name).suffix or ""
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            tmp.write(data)
            tmp.flush()
            return extract(Path(tmp.name))

    def from_html(self, html: str) -> ExtractResult:
        return extract_html_clean(html)


_REGISTRY: dict[str, Extractor] = {
    RagExtractor.name: RagExtractor(),
}


def get_extractor(name: str) -> Extractor:
    """Look up an extractor by name. Falls back to the rag extractor for
    unknown names."""
    return _REGISTRY.get(name) or _REGISTRY[RagExtractor.name]


def select_extractor(*, kind: str, share_prepared_docs: bool) -> Extractor:
    """Pick the extractor for an ingestion run.

    Currently always returns the rag extractor: rag chunks its segment
    output, and graph consumes ``full_text`` (either from a fresh prepare
    pass or, in combo mode, from the Documents rag just wrote).
    """
    del kind, share_prepared_docs
    return _REGISTRY[RagExtractor.name]
