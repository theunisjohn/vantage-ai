"""Retrieval-enhancement modules used by the embedded-documents adapter.

Each module operates on the query or the hit list produced by the vector
store. They are orchestrated from ``EmbeddedDocumentsAdapter`` and toggled
per workspace via the latest ``app.workspace_config`` snapshot.
"""

from .fusion import rrf_fuse
from .hyde import generate_hypothetical_document
from .query_expansion import expand_query
from .query_rewrite import rewrite_query
from .reranker import cross_encoder_rerank_hits, rerank_hits

__all__ = [
    "rewrite_query",
    "expand_query",
    "generate_hypothetical_document",
    "rerank_hits",
    "cross_encoder_rerank_hits",
    "rrf_fuse",
]
