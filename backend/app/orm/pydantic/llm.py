import uuid
from typing import Any

from pydantic import BaseModel, model_validator


class CreateLlmProviderRequest(BaseModel):
    name: str
    provider: str
    llm_type: str = "completion"
    is_activated: bool = False
    is_default: bool = False
    config: dict[str, Any] = {}


class UpdateLlmProviderRequest(BaseModel):
    name: str | None = None
    provider: str | None = None
    llm_type: str | None = None
    is_activated: bool | None = None
    is_default: bool | None = None
    config: dict[str, Any] | None = None


class LlmProviderResponse(BaseModel):
    id: uuid.UUID
    name: str
    provider: str
    llm_type: str
    is_activated: bool
    is_default: bool
    # Fixed providers can't be deleted. Only embedding providers carry the
    # column; completion providers fall back to the default.
    is_fixed: bool = False
    config: dict[str, Any] | None
    # Verified embedding width, probed at save time and mirrored from
    # config['dimensions']. None for completion providers (or embedding
    # providers saved before dimension probing existed).
    dimensions: int | None = None
    # Non-blocking warning set when the save couldn't verify the embedding
    # dimension (probe failed) or measured an unsupported width. Only present
    # on the create/update response that ran the probe; None otherwise.
    dimension_warning: str | None = None

    @model_validator(mode="after")
    def _fill_dimensions(self) -> "LlmProviderResponse":
        if self.dimensions is None and self.config:
            dim = self.config.get("dimensions")
            if isinstance(dim, int):
                self.dimensions = dim
        return self

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Provider catalogue (read from config/llm_providers_registry.json)
# ---------------------------------------------------------------------------

class ProviderConfigField(BaseModel):
    key: str
    display_label: str | None = None
    description: str | None = None
    field_type: str | None = None  # 'password' | 'url' | 'lookup' | None (plain text)
    lookup_function: str | None = None
    # Optional prefill shown in the create form when the operator hasn't typed
    # a value (e.g. a provider's default OpenAI-compatible base_url).
    default_value: str | None = None


class ProviderCatalogueEntry(BaseModel):
    key: str
    label: str
    description: str | None = None
    icon: str | None = None
    required_config_fields: list[ProviderConfigField] = []
    optional_config_fields: list[ProviderConfigField] = []
    supported_model_types: list[str] = []  # 'completion' | 'embedding'
    supports_model_listing: bool = False


# ---------------------------------------------------------------------------
# Model lookup (used by create/edit provider UI)
# ---------------------------------------------------------------------------

class ModelLookupRequest(BaseModel):
    provider: str
    type: str = "completion"  # 'completion' | 'embedding'
    api_key: str | None = None
    base_url: str | None = None
    organization: str | None = None
    project: str | None = None
