import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Linked-model sub-schemas
# ---------------------------------------------------------------------------

class WorkspaceLlmProviderItem(BaseModel):
    llm_provider_id: uuid.UUID
    is_default: bool = False


class WorkspaceLlmProviderResponse(BaseModel):
    id: uuid.UUID
    llm_provider_id: uuid.UUID
    is_default: bool

    model_config = {"from_attributes": True}


class WorkspaceSkillItem(BaseModel):
    skill_id: uuid.UUID


class WorkspaceSkillResponse(BaseModel):
    id: uuid.UUID
    skill_id: uuid.UUID

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Skill registry & CRUD
# ---------------------------------------------------------------------------

class SkillRegistryFieldOption(BaseModel):
    key: str
    display_label: str


class SkillRegistryField(BaseModel):
    key: str
    display_label: str | None = None
    description: str | None = None
    field_type: str | None = None  # 'text' | 'textarea' | 'numeric' | 'dropdown' | 'password' | 'boolean'
    options: list[SkillRegistryFieldOption] = []
    # Optional discriminator clause. Maps a *sibling* field key (e.g.
    # ``service_type``) to the list of values for which this field is
    # rendered. Absent ⇒ always visible. Used by the form to hide fields
    # that don't apply to the current backend choice (Tavily vs SearXNG,
    # SQL dialect-specific knobs, …). The save action only persists fields
    # that the form actually rendered, so hidden fields are stripped on
    # save without a separate backend filter.
    visible_when: dict[str, list[str]] = {}


class SkillRegistryEntry(BaseModel):
    key: str
    icon: str | None = None
    required_config_keys: list[SkillRegistryField] = []
    optional_config_keys: list[SkillRegistryField] = []


class CreateSkillRequest(BaseModel):
    name: str
    identifier: str
    description: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    is_fixed: bool = False


class UpdateSkillRequest(BaseModel):
    name: str | None = None
    identifier: str | None = None
    description: str | None = None
    config: dict[str, Any] | None = None
    is_fixed: bool | None = None


class SkillResponse(BaseModel):
    id: uuid.UUID
    name: str
    identifier: str
    description: str | None
    config: dict[str, Any] | None
    is_fixed: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DiscoverMcpToolsRequest(BaseModel):
    """Body for POST /workspaces/skills/discover-mcp.

    Driven by the SkillForm 'Discover' button: the partially-filled
    config is sent live to the backend, which opens a transient MCP
    session and returns the advertised tool list. The DB is not touched.
    The user then reviews and saves.
    """
    config: dict[str, Any] = Field(default_factory=dict)


class DiscoveredMcpTool(BaseModel):
    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(default_factory=dict)


class DiscoverMcpToolsResponse(BaseModel):
    tools: list[DiscoveredMcpTool]


class WorkspaceDataSourceItem(BaseModel):
    data_source_id: uuid.UUID


class WorkspaceDataSourceResponse(BaseModel):
    id: uuid.UUID
    data_source_id: uuid.UUID

    model_config = {"from_attributes": True}


class WorkspacePromptStoreItem(BaseModel):
    prompt_store_id: uuid.UUID
    # Role of this prompt for the workspace: system | preamble | classifier.
    # Lives on the link so one prompt can be reused under different roles.
    prompt_type: str = "system"


class WorkspacePromptStoreResponse(BaseModel):
    prompt_store_id: uuid.UUID
    prompt_type: str

    model_config = {"from_attributes": True}


class WorkspaceGroupItem(BaseModel):
    group_id: uuid.UUID


# ---------------------------------------------------------------------------
# Workspace requests
# ---------------------------------------------------------------------------

class CreateWorkspaceRequest(BaseModel):
    name: str
    slug: str
    description: str | None = None
    config: dict[str, Any] | None = None
    config_layout: dict[str, Any] | None = None
    llm_providers: list[WorkspaceLlmProviderItem] | None = None
    skills: list[WorkspaceSkillItem] | None = None
    data_sources: list[WorkspaceDataSourceItem] | None = None
    prompt_stores: list[WorkspacePromptStoreItem] | None = None
    groups: list[WorkspaceGroupItem] | None = None


class PublishWorkspaceRequest(BaseModel):
    published: bool


class SeedDefaultCanvasRequest(BaseModel):
    """Body for POST /workspaces/seed-default-canvas. The provider to place on
    the first-run canvas; omitted, the backend falls back to the default
    completion provider."""
    llm_provider_id: uuid.UUID | None = None


class UpdateWorkspaceRequest(BaseModel):
    name: str | None = None
    slug: str | None = None
    description: str | None = None
    config: dict[str, Any] | None = None
    config_layout: dict[str, Any] | None = None
    llm_providers: list[WorkspaceLlmProviderItem] | None = None
    skills: list[WorkspaceSkillItem] | None = None
    data_sources: list[WorkspaceDataSourceItem] | None = None
    prompt_stores: list[WorkspacePromptStoreItem] | None = None
    groups: list[WorkspaceGroupItem] | None = None


# ---------------------------------------------------------------------------
# Workspace response
# ---------------------------------------------------------------------------

class WorkspaceResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str | None
    config: dict[str, Any] | None
    config_layout: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
    # When set, the workspace is published and visible to consumers; NULL =
    # unpublished (hidden from consumers regardless of access rights).
    published_at: datetime | None = None
    llm_providers: list[WorkspaceLlmProviderResponse] = []
    skills: list[WorkspaceSkillResponse] = []
    data_sources: list[WorkspaceDataSourceResponse] = []
    prompt_stores: list[WorkspacePromptStoreResponse] = []
    groups: list[uuid.UUID] = []

    model_config = {"from_attributes": True}
