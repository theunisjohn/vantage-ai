"""Built-in retrievers — register on import."""

from __future__ import annotations

from ..retriever import register_retriever
from .graph import GraphRetriever
from .rag import RagRetriever
from .tabular import TabularRetriever

register_retriever(RagRetriever.kind, RagRetriever)
register_retriever(GraphRetriever.kind, GraphRetriever)
register_retriever(TabularRetriever.kind, TabularRetriever)
