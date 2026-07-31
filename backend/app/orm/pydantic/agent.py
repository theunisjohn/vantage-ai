import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Chat request / response
# ---------------------------------------------------------------------------

class ChatAttachment(BaseModel):
    """One user-uploaded file riding along with a chat turn.

    ``data_b64`` is the raw file content, base64-encoded by the browser.
    Validation (count, per-file size, mime allowlist) happens in
    ``app.agent.attachments`` so the limits live next to the processing."""

    name: str
    mime: str
    data_b64: str


class AgentChatRequest(BaseModel):
    query: str
    llm_provider_id: uuid.UUID | None = None
    attachments: list[ChatAttachment] = []


class ToolInvocationTrace(BaseModel):
    tool_call_id: str
    name: str
    arguments: dict[str, Any]
    result: str
    error: str | None = None


class AgentChatResponse(BaseModel):
    message_id: uuid.UUID
    response: str
    tool_trace: list[ToolInvocationTrace]
    iterations: int
    path: str | None = None  # 'agent' | 'workflow' | None


# ---------------------------------------------------------------------------
# Message history
# ---------------------------------------------------------------------------

class ThreadMessageResponse(BaseModel):
    id: uuid.UUID
    thread_id: uuid.UUID
    role: str
    content: str
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None
    tool_name: str | None = None
    llm_provider_id: uuid.UUID | None = None
    turn_ord: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Per-turn stats (analytics on a single assistant reply)
# ---------------------------------------------------------------------------

class ThreadStatsResponse(BaseModel):
    id: uuid.UUID
    thread_id: uuid.UUID
    assistant_message_id: uuid.UUID | None = None
    user_query: str
    assistant_answer: str
    retrieval_mode: str | None = None
    # Router decision: 'agent' or 'workflow' when the classifier was
    # consulted, NULL when the query router was disabled.
    retrieval_path: str | None = None
    tool_calls: list[Any] | None = None
    tokens_in: int
    tokens_out: int
    user_rating: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class UpdateThreadStatsRatingRequest(BaseModel):
    # 0 = thumbs down, 1 = thumbs up, None = clear.
    user_rating: int | None


class WorkspaceStatsSummary(BaseModel):
    """Averaged turn stats for one workspace (agent), across the calling
    user's own threads. Backs the per-agent overview in the playground lane."""

    workspace_id: uuid.UUID
    turns: int
    avg_tokens_in: float | None = None
    avg_tokens_out: float | None = None
    avg_elapsed_ms: float | None = None
    # Mean of recorded 0/1 ratings (thumbs-up fraction), or None if unrated.
    avg_rating: float | None = None
