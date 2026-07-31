import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

# The consumer dashboard's toy-box tools operate on the trailing slice of a
# thread's visible transcript. ``turns`` counts visible (user/assistant)
# messages, newest last; it is clamped server-side as well.
MAX_TOYBOX_TURNS = 20

ToyboxTransformTool = Literal["humanizer", "visualizer", "summarizer"]
ToyboxExportFormat = Literal["md", "pdf", "pptx"]


class ToyboxTransformRequest(BaseModel):
    tool: ToyboxTransformTool
    turns: int = Field(default=1, ge=1, le=MAX_TOYBOX_TURNS)
    llm_provider_id: uuid.UUID | None = None
    # Optional name for the stored artifact; falls back to a
    # tool-timestamp filename when omitted.
    name: str | None = Field(default=None, max_length=120)


class ToyboxTransformResponse(BaseModel):
    tool: ToyboxTransformTool
    # ``markdown`` renders ``content``; ``dashboard`` renders ``spec`` (the
    # visualizer's sanitized chart/KPI description).
    kind: Literal["markdown", "dashboard"]
    content: str | None = None
    spec: dict[str, Any] | None = None


class ToyboxExportRequest(BaseModel):
    format: ToyboxExportFormat
    turns: int = Field(default=1, ge=1, le=MAX_TOYBOX_TURNS)
    # Optional name for the download + stored artifact.
    name: str | None = Field(default=None, max_length=120)
