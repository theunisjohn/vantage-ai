from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from ..orm.models.documents import Classification
from ..rag.metadata import ExtractResult

PipelineName = Literal["rag", "graph", "tabular"]


@dataclass
class PreparedDoc:
    document_id: uuid.UUID
    data_source_id: uuid.UUID
    source_uri: str
    source_hash: str
    doc_type: str
    original_filename: str | None
    classification: Classification
    extract_result: ExtractResult
    full_text: str
    source_metadata: dict[str, Any] = field(default_factory=dict)
    is_new: bool = True
