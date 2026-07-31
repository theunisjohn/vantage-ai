import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ....core.provider_secrets import (
    ProviderNamespace,
    delete_provider_secrets,
    extract_and_store_secrets,
    get_provider_spec,
    inject_secrets,
    _load_registry,
)
from ....orm.pydantic.llm import ProviderCatalogueEntry
from ....llm.base import LLMProviderError
from ....llm.factory import list_models_from_provider, probe_embedding_dimension
from ....llm.helpers import list_llm_models
from ....orm.models.llm import EmbeddingProvider, LlmProvider
from ....orm.repository import database as repo
from ....rag.setup import SUPPORTED_EMBEDDING_DIMS


ProviderRow = LlmProvider | EmbeddingProvider


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

def _get_provider_spec(provider_key: str) -> dict:
    try:
        return get_provider_spec(provider_key)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown provider '{provider_key}'. Valid: {list(_load_registry().keys())}",
        )


def list_provider_catalogue() -> list[ProviderCatalogueEntry]:
    """Return every provider definition from the registry JSON.

    Reads from :func:`_load_registry` (lru-cached) so this is effectively
    in-memory after the first call.
    """
    return [
        ProviderCatalogueEntry(**spec)
        for spec in _load_registry().values()
    ]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

# Config keys renamed when a provider's adapter changed shape. Rows saved
# under the old names round-trip through the edit form, so we rename on the
# way in rather than rejecting them as unknown fields.
_RENAMED_CONFIG_KEYS: dict[str, dict[str, str]] = {
    # Classic Azure OpenAI → Azure AI Foundry (OpenAI-compatible /openai/v1).
    "azure_openai": {"endpoint": "base_url", "deployment_name": "model_name"},
}


def _migrate_legacy_config(provider_key: str, config: dict[str, Any]) -> dict[str, Any]:
    """Return ``config`` with any renamed keys moved to their current names."""
    renames = _RENAMED_CONFIG_KEYS.get(provider_key)
    if not renames:
        return config
    out = dict(config)
    for old, new in renames.items():
        if old not in out:
            continue
        value = out.pop(old)
        # An explicit new-name value always wins over the legacy one.
        if not out.get(new) and value:
            out[new] = value
    if provider_key == "azure_openai":
        # Classic dated api-versions ("2024-10-21") only mean something on the
        # retired deployment-path route; drop them so the Foundry default
        # applies instead of leaving a dead value in the form.
        version = (out.get("api_version") or "").strip()
        if version and version != "preview" and not version.endswith("-preview"):
            out.pop("api_version")
    return out


def _validate_config(provider_key: str, config: dict[str, Any], *, partial: bool = False) -> None:
    spec = _get_provider_spec(provider_key)

    required_keys = {f["key"] for f in spec.get("required_config_fields", [])}
    optional_keys = {f["key"] for f in spec.get("optional_config_fields", [])}
    allowed_keys = required_keys | optional_keys

    unknown = set(config.keys()) - allowed_keys
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown config fields for '{provider_key}': {sorted(unknown)}. "
                   f"Allowed: {sorted(allowed_keys)}",
        )

    if not partial:
        missing = required_keys - set(config.keys())
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"Missing required config fields for '{provider_key}': {sorted(missing)}",
            )


def _validate_llm_type(provider_key: str, llm_type: str) -> None:
    spec = _get_provider_spec(provider_key)
    supported = spec.get("supported_model_types", [])
    if llm_type not in supported:
        raise HTTPException(
            status_code=400,
            detail=f"llm_type '{llm_type}' not supported by '{provider_key}'. "
                   f"Supported: {supported}",
        )


# ---------------------------------------------------------------------------
# Table dispatch
# ---------------------------------------------------------------------------

def _model_for(llm_type: str) -> tuple[type[ProviderRow], ProviderNamespace]:
    if llm_type == "embedding":
        return EmbeddingProvider, "embedding_provider"
    return LlmProvider, "llm_provider"


def _namespace_for(row: ProviderRow) -> ProviderNamespace:
    return "embedding_provider" if isinstance(row, EmbeddingProvider) else "llm_provider"


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

async def _another_default_exists(
    db: AsyncSession,
    model: type[ProviderRow],
    *,
    exclude_id: uuid.UUID | None = None,
) -> bool:
    stmt = select(model.id).where(model.is_default.is_(True))
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    result = await db.execute(stmt.limit(1))
    return result.scalar_one_or_none() is not None


async def _verify_embedding_dimension(row: EmbeddingProvider) -> str | None:
    """Probe the embedding model's output width and validate it.

    Embeds a probe string to measure the model's real dimension and, on
    success, persists it onto ``row.config['dimensions']``. Call after secrets
    are stored so the rebuilt client can inject the API key from the vault.

    Outcomes:

    * A ``config['dimensions']`` was supplied (e.g. a Matryoshka model like
      Gemini, where the operator picks the output width) but isn't supported →
      raise HTTP 400 up front, before any network call.
    * Probe couldn't reach/measure the model (e.g. a provider that doesn't
      serve embeddings at the OpenAI ``/v1/embeddings`` path, like HF) →
      returns a non-blocking warning; the save proceeds with the dimension
      left unset.
    * Probe succeeded → persists the measured width. If it isn't one Vantage
      has a pgvector column for, raises HTTP 400 (the provider is known to be
      unusable, so the save is blocked). For flexible-dimension models the
      probe requests the configured width, so it comes back already validated.
    """
    supported = ", ".join(str(d) for d in SUPPORTED_EMBEDDING_DIMS)

    # If the operator pinned a dimension (Matryoshka models — Gemini), validate
    # it before probing so the message names the configured value rather than
    # whatever the API happened to return. Form values arrive as strings, so
    # coerce and normalise to an int (or reject a non-numeric entry).
    configured = (row.config or {}).get("dimensions")
    if configured is not None and configured != "":
        try:
            configured_int = int(configured)
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Embedding dimension for '{row.name}' must be a number. "
                    f"Supported dimensions: ({supported})."
                ),
            )
        if configured_int not in SUPPORTED_EMBEDDING_DIMS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Configured embedding dimension {configured_int} for "
                    f"'{row.name}' is not supported. Supported dimensions: "
                    f"({supported})."
                ),
            )
        # Persist as an int so the client sends a numeric `dimensions` param.
        row.config = {**(row.config or {}), "dimensions": configured_int}

    try:
        dim = await probe_embedding_dimension(row)
    except LLMProviderError:
        return (
            "Dimensions of the embedding model could not be verified. Make sure "
            f"it is in the range ({supported})."
        )

    if dim not in SUPPORTED_EMBEDDING_DIMS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Embedding model for '{row.name}' produces {dim}-dimensional "
                f"vectors, which Vantage does not support. Supported dimensions: "
                f"({supported})."
            ),
        )

    # Persist the verified width so retrieval/ingestion don't have to re-probe.
    row.config = {**(row.config or {}), "dimensions": dim}
    return None


async def _find_provider_or_404(
    db: AsyncSession, provider_id: uuid.UUID,
) -> ProviderRow:
    for model in (LlmProvider, EmbeddingProvider):
        result = await db.execute(select(model).where(model.id == provider_id))
        row = result.scalar_one_or_none()
        if row is not None:
            return row
    raise HTTPException(status_code=404, detail="Provider not found")


# ---------------------------------------------------------------------------
# Service functions
# ---------------------------------------------------------------------------

async def create_llm_provider(
    db: AsyncSession,
    *,
    name: str,
    provider: str,
    llm_type: str,
    is_activated: bool,
    is_default: bool,
    config: dict[str, Any],
) -> ProviderRow:
    _get_provider_spec(provider)
    _validate_llm_type(provider, llm_type)
    config = _migrate_legacy_config(provider, config)
    _validate_config(provider, config, partial=False)

    model, namespace = _model_for(llm_type)

    if is_default and await _another_default_exists(db, model):
        await db.execute(
            update(model)
            .where(model.is_default.is_(True))
            .values(is_default=False)
        )

    row = model(
        name=name,
        provider=provider,
        llm_type=llm_type,
        is_activated=is_activated,
        is_default=is_default,
    )
    db.add(row)
    await db.flush()

    clean_config = extract_and_store_secrets(namespace, row.id, provider, config)
    row.config = clean_config

    # Embedding providers: probe the model's vector width (secrets are in the
    # vault now, so the rebuilt client can reach it). Non-blocking — a probe
    # failure or unsupported dimension returns a warning surfaced on the
    # response, not a rejected save.
    warning: str | None = None
    if isinstance(row, EmbeddingProvider):
        warning = await _verify_embedding_dimension(row)

    await db.commit()
    await db.refresh(row)
    row.dimension_warning = warning
    return row


async def get_llm_provider(db: AsyncSession, provider_id: uuid.UUID) -> ProviderRow:
    row = await _find_provider_or_404(db, provider_id)
    # Renamed keys are migrated on the way out as well as on save, so the edit
    # form prefills from a row that predates the rename instead of showing a
    # blank field the operator has to retype.
    row.config = _migrate_legacy_config(
        row.provider,
        inject_secrets(_namespace_for(row), row.id, row.provider, row.config),
    )
    return row


async def list_llm_providers(db: AsyncSession) -> list[ProviderRow]:
    providers: list[ProviderRow] = []
    for model in (LlmProvider, EmbeddingProvider):
        result = await db.execute(select(model))
        providers.extend(result.scalars().all())
    for p in providers:
        p.config = _migrate_legacy_config(
            p.provider,
            inject_secrets(_namespace_for(p), p.id, p.provider, p.config),
        )
    return providers


async def update_llm_provider(
    db: AsyncSession,
    provider_id: uuid.UUID,
    *,
    name: str | None,
    provider: str | None,
    llm_type: str | None,
    is_activated: bool | None,
    is_default: bool | None,
    config: dict[str, Any] | None,
) -> ProviderRow:
    row = await _find_provider_or_404(db, provider_id)
    namespace = _namespace_for(row)

    if llm_type is not None and llm_type != row.llm_type:
        raise HTTPException(
            status_code=400,
            detail="llm_type cannot be changed after creation; delete and recreate instead.",
        )

    effective_provider = provider if provider is not None else row.provider

    if provider is not None:
        _get_provider_spec(effective_provider)

    if config is not None:
        config = _migrate_legacy_config(effective_provider, config)
        _validate_config(effective_provider, config, partial=True)
        clean_config = extract_and_store_secrets(namespace, row.id, effective_provider, config)
        # The stored config is merged into, so a row saved under the old key
        # names keeps them forever unless we migrate what's already there too.
        merged = _migrate_legacy_config(effective_provider, dict(row.config or {}))
        merged.update(clean_config)
        row.config = merged

    if name is not None:
        row.name = name
    if provider is not None:
        row.provider = provider
    if is_activated is not None:
        row.is_activated = is_activated
    if is_default is not None:
        model = type(row)
        if is_default and await _another_default_exists(db, model, exclude_id=row.id):
            await db.execute(
                update(model)
                .where(model.id != row.id, model.is_default.is_(True))
                .values(is_default=False)
            )
        row.is_default = is_default

    # Re-probe when the model could have changed (config or provider edited).
    # Non-blocking — returns a warning surfaced on the response.
    warning: str | None = None
    if isinstance(row, EmbeddingProvider) and (config is not None or provider is not None):
        warning = await _verify_embedding_dimension(row)

    await db.commit()
    await db.refresh(row)
    _invalidate_provider_cache(row)
    row.config = inject_secrets(namespace, row.id, row.provider, row.config)
    row.dimension_warning = warning
    return row


async def list_llm_provider_models(
    db: AsyncSession, provider_id: uuid.UUID, *, type: str,
) -> list[str]:
    if type not in ("completion", "embedding"):
        raise HTTPException(
            status_code=400,
            detail="type must be 'completion' or 'embedding'",
        )
    row = await _find_provider_or_404(db, provider_id)
    try:
        return await list_models_from_provider(row, type=type)
    except LLMProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))


async def lookup_models_for_provider(
    *,
    provider: str,
    type: str,
    api_key: str | None,
    base_url: str | None,
    organization: str | None,
    project: str | None,
) -> list[str]:
    """Thin wrapper that turns :class:`LLMProviderError` into HTTP 400.

    Used by the create/edit provider UI before anything is persisted, so
    the inputs are raw form values, not vault-backed secrets.
    """
    _get_provider_spec(provider)
    try:
        return await list_llm_models(
            provider,
            type=type,
            api_key=api_key,
            base_url=base_url,
            organization=organization,
            project=project,
        )
    except LLMProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


async def delete_llm_provider(db: AsyncSession, provider_id: uuid.UUID) -> None:
    row = await _find_provider_or_404(db, provider_id)
    if isinstance(row, EmbeddingProvider) and bool(row.is_fixed):
        raise HTTPException(
            status_code=409,
            detail="This embedding provider is fixed and cannot be deleted.",
        )
    delete_provider_secrets(_namespace_for(row), row.id, row.provider)
    await db.delete(row)
    await db.commit()
    _invalidate_provider_cache(row)


def _invalidate_provider_cache(row: ProviderRow) -> None:
    if isinstance(row, EmbeddingProvider):
        repo.invalidate_embedding_provider(row.id)
    else:
        repo.invalidate_llm_provider(row.id)
