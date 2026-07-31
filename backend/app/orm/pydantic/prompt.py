import uuid

from pydantic import BaseModel, Field


class CreatePromptRequest(BaseModel):
    # `domain` groups prompts for browsing/filtering (formerly the prompt
    # library's domain). `title` is the display label used by the builder.
    domain: str = Field(default="Custom", max_length=64)
    title: str = Field(..., max_length=64)
    prompt_text: str
    # prompt_type is no longer a property of the prompt itself — it lives on the
    # workspace→prompt link (WorkspacePromptStore.prompt_type), chosen on the
    # builder canvas. Prompts are typeless here so the prompt list isn't
    # duplicated per type.
    workspaces: list[uuid.UUID] = Field(default_factory=list)


class UpdatePromptRequest(BaseModel):
    domain: str | None = Field(default=None, max_length=64)
    title: str | None = Field(default=None, max_length=64)
    prompt_text: str | None = None
    workspaces: list[uuid.UUID] | None = None


class PromptResponse(BaseModel):
    id: uuid.UUID
    domain: str
    title: str
    prompt_text: str
    workspaces: list[uuid.UUID] = Field(default_factory=list)

    model_config = {"from_attributes": True}
