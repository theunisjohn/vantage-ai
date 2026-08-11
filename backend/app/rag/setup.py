"""Constants shared by the RAG read/write paths.

The pgvector extension, the per-dimension embedding columns and their ivfflat
indexes, the ``classification_rank`` function and the RLS policies are all
provisioned at system initialization by ``db/db_init.sh`` (extensions, the
``vantage_rag_reader`` role and its grants) and ``db/runtime_schema_tables.sql``
(columns, indexes, policies). Nothing here issues DDL at runtime.
"""

from __future__ import annotations

# Dimensions Vantage supports for embeddings. A pre-sized pgvector column +
# ivfflat index exists for each in db/runtime_schema_tables.sql, so an
# embedding provider must emit one of these widths. 384 = local all-MiniLM,
# 768 = many HF/Ollama models, 1024 = mxbai/e5-large,
# 1536 = OpenAI text-embedding-3-small/ada-002.
# The provider save flow probes the model and rejects any other dimension.
SUPPORTED_EMBEDDING_DIMS = (384, 768, 1024, 1536)

# Low-privilege role that retrieval transactions SET LOCAL ROLE into so RLS
# actually applies. The app's connection role is a superuser/owner and would
# otherwise bypass RLS entirely. NOLOGIN — it's only reached via SET ROLE.
# Created by db/db_init.sh.
RAG_READER_ROLE = "vantage_rag_reader"


def embedding_column_name(dim: int) -> str:
    """Per-dimension embedding column, e.g. dim=384 -> 'embedding_384'.

    Chunks store their vector in the column matching their model's output
    dimension so providers of different widths (local 384, OpenAI 1536) can
    coexist in one table. Retrieval compares only same-dim vectors. Every
    supported column already exists — this only resolves the name.
    """
    if dim not in SUPPORTED_EMBEDDING_DIMS:
        supported = ", ".join(str(d) for d in SUPPORTED_EMBEDDING_DIMS)
        raise ValueError(
            f"Unsupported embedding dimension {dim}; supported: {supported}"
        )
    return f"embedding_{dim}"
