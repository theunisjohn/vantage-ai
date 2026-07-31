import uuid
from datetime import datetime

from pydantic import BaseModel

# Where an artifact came from: one of the toy-box tools, or the extracted
# text of a chat attachment. Kept as a plain str server-side so new sources
# never break old rows; the frontend maps known values to labels.
class ArtifactResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    thread_id: uuid.UUID | None
    source: str
    filename: str
    mime: str
    size_bytes: int
    created_at: datetime

    model_config = {"from_attributes": True}
