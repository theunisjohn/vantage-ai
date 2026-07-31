import uuid
from datetime import datetime

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Thread
# ---------------------------------------------------------------------------

class CreateThreadRequest(BaseModel):
    label: str
    last_used_llm_provider_id: uuid.UUID | None = None


class UpdateThreadRequest(BaseModel):
    label: str | None = None
    last_used_llm_provider_id: uuid.UUID | None = None


class ThreadResponse(BaseModel):
    id: uuid.UUID
    label: str
    workspace_id: uuid.UUID
    user_id: uuid.UUID | None
    last_used: datetime
    last_used_llm_provider_id: uuid.UUID | None

    model_config = {"from_attributes": True}
