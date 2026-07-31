"""Shared ingestion orchestration.

The `prepare` stage fetches + cleans + registers Postgres Document rows.
Consumers (RAG, graph, …) register themselves in `registry.PIPELINES`
and receive `list[PreparedDoc]` from the orchestrator.
"""

# Side-effect imports so consumers register themselves at import time.
from ..rag import consumer as _rag_consumer  # noqa: F401
from ..graph import consumer as _graph_consumer  # noqa: F401
from ..graph import tabular_consumer as _tabular_consumer  # noqa: F401

from .orchestrator import IngestionRunError, OrchestratorResult, run_pipelines
from .prepare import prepare_data_source
from .types import PreparedDoc, PipelineName

__all__ = [
    "IngestionRunError",
    "OrchestratorResult",
    "PipelineName",
    "PreparedDoc",
    "prepare_data_source",
    "run_pipelines",
]
