import uuid
from typing import Any

from pydantic import BaseModel, Field


class TrainSqlSkillRequest(BaseModel):
    """Optional body of POST /data/skills/{skill_id}/train-sql. ``config``
    carries the *live* form values so Train Now uses what the operator sees,
    not the last-saved row. Underscore-prefixed keys are ignored; nothing
    from this override is persisted — only the training result is cached."""
    config: dict[str, Any] = Field(default_factory=dict)


class TrainSqlSkillResponse(BaseModel):
    """Result of POST /data/skills/{skill_id}/train-sql. The summary is also
    cached on the skill row at ``config["_training_summary"]`` so the agent
    runtime can splice it into the SQL tool description on every chat turn
    without re-running training."""
    summary: str
    tables_introspected: list[str]
    # Sample rows actually pulled during training: total and per table.
    # Tables that errored or were empty are absent from ``sample_rows``.
    # ``sample_limit`` is the per-table cap that was requested, so callers
    # can tell "table ran out of rows" apart from "limit was lower".
    sample_count: int
    sample_rows: dict[str, int] = {}
    sample_limit: int = 0
    driver_type: str
    llm_provider_id: uuid.UUID
    trained_at: str  # ISO-8601 UTC timestamp


class DocumentCollectionResponse(BaseModel):
    id: uuid.UUID
    name: str
    document_count: int


class CreateDocumentCollectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class UpdateDocumentCollectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class CreateDataConnectorRequest(BaseModel):
    name: str
    vendor: str
    identifier: str
    config: dict[str, Any] = Field(default_factory=dict)


class UpdateDataConnectorRequest(BaseModel):
    name: str | None = None
    vendor: str | None = None
    identifier: str | None = None
    config: dict[str, Any] | None = None


class DataConnectorResponse(BaseModel):
    id: uuid.UUID
    name: str
    vendor: str
    identifier: str
    config: dict[str, Any] | None

    model_config = {"from_attributes": True}


class CreateDataSourceRequest(BaseModel):
    name: str
    data_connector_id: uuid.UUID
    config: dict[str, Any] = Field(default_factory=dict)


class UpdateDataSourceRequest(BaseModel):
    name: str | None = None
    data_connector_id: uuid.UUID | None = None
    config: dict[str, Any] | None = None


class DataSourceResponse(BaseModel):
    id: uuid.UUID
    name: str
    data_connector_id: uuid.UUID
    config: dict[str, Any] | None

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Connector catalogue (read from config/data_connector_registry.json)
# ---------------------------------------------------------------------------

class DataConnectorConfigField(BaseModel):
    key: str
    display_label: str | None = None
    description: str | None = None
    icon: str | None = None
    field_type: str | None = None  # 'password' | 'boolean' | 'list' | 'json' | None
    placeholder: str | None = None
    # Registry-supplied value the UI form uses to pre-fill a text field on
    # create (a saved value wins in edit mode).
    default_value: str | None = None


class DataConnectorLocationConfigField(DataConnectorConfigField):
    """Location config field — like DataConnectorConfigField but each entry
    declares whether it is `required` so the form can render the right
    indicator and the backend can validate the payload generically.
    """
    required: bool = False


class DataConnectorLocationConfig(BaseModel):
    fields: list[DataConnectorLocationConfigField] = []


class DataConnectorDataSourceSpec(BaseModel):
    location_config: DataConnectorLocationConfig = Field(
        default_factory=DataConnectorLocationConfig
    )
    required_config_fields: list[DataConnectorConfigField] = []
    optional_config_fields: list[DataConnectorConfigField] = []
    supported_file_types: list[str] = []


class DataConnectorCatalogueEntry(BaseModel):
    key: str
    display_label: str
    description: str | None = None
    icon: str | None = None
    required_credentials_fields: list[DataConnectorConfigField] = []
    optional_credentials_fields: list[DataConnectorConfigField] = []
    data_source: DataConnectorDataSourceSpec = Field(
        default_factory=DataConnectorDataSourceSpec
    )
