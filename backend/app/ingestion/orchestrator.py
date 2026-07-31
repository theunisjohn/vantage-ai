from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from ..core.database import AsyncSessionLocal
from ..core.logger import get_logger
from ..orm.models.ingestion import Ingestion
from ..orm.repository import database as repo
from . import registry
from .prepare import prepare_data_source
from .runtime_config import runtime_settings_for_ingestion
from .types import PreparedDoc

logger = get_logger("INGEST/ORCHESTRATOR")


@dataclass
class OrchestratorResult:
    data_source_id: uuid.UUID
    pipelines_run: list[str]
    prepared_count: int
    results: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "data_source_id": str(self.data_source_id),
            "pipelines_run": self.pipelines_run,
            "prepared_count": self.prepared_count,
            "results": self.results,
        }


class IngestionRunError(Exception):
    """Raised when one or more pipelines in a run failed at the data level
    (bad credentials, unreachable source, parse errors, …) as opposed to a
    structural crash of the orchestrator itself.

    Every pipeline is still attempted and its failure logged to
    ``runtime.app_log`` before this is raised, so the run's app_log rows are
    complete. Raising propagates the failure to the Prefect flow so the run is
    marked Failed instead of silently Completed; the message carries the
    ``run_id`` so operators can pull the matching app_log rows, and
    ``result`` holds the partial OrchestratorResult (successful pipelines
    included)."""

    def __init__(
        self,
        *,
        run_id: uuid.UUID,
        data_source_id: uuid.UUID,
        failures: list[dict[str, Any]],
        result: "OrchestratorResult",
    ) -> None:
        self.run_id = run_id
        self.data_source_id = data_source_id
        self.failures = failures
        self.result = result
        failed_kinds = ", ".join(f["pipeline"] for f in failures)
        super().__init__(
            f"Ingestion run {run_id} for data_source {data_source_id} had "
            f"{len(failures)} failed pipeline(s): {failed_kinds}. "
            f"See runtime.app_log rows where run_id = '{run_id}'."
        )


async def _load_ingestions_for_data_source(
    data_source_id: uuid.UUID,
) -> list[tuple[Ingestion, dict[str, Any]]]:
    """Load every Ingestion configured for a data source along with its
    latest IngestionConfig payload. Returned rows are expunged so they can
    be referenced after the session closes — the config dict is a plain
    Python dict, so it travels safely without a session attached.
    """
    async with AsyncSessionLocal() as db:
        rows = await repo.list_ingestions_by_data_source_id(db, data_source_id)
        configs: list[dict[str, Any]] = []
        for row in rows:
            configs.append(await repo.get_latest_ingestion_config_dict(db, row.id))
        for row in rows:
            db.expunge(row)
        return list(zip(rows, configs))


async def _run_for_ingestion(
    ingestion: Ingestion,
    config: dict[str, Any],
    *,
    run_id: uuid.UUID,
    workspace_id: uuid.UUID | None,
    run_document_ids: set[uuid.UUID],
    force_reingest: bool = False,
) -> dict[str, Any]:
    """Run the single pipeline declared by this Ingestion's ``kind``.

    Returns the consumer's stats dict. Prepare runs unconditionally
    (it's responsible for fetching, cleaning, and registering Documents).
    The ``config`` dict is the latest active ``IngestionConfig`` payload,
    loaded once by :func:`_load_ingestions_for_data_source` and threaded
    through ``ctx`` so each consumer reads from a stable snapshot.

    ``run_document_ids`` accumulates the Document ids touched by earlier
    pipelines of the same run; prepare reuses those instead of deleting
    them, so a 'reingest' policy on the second pipeline can't wipe the
    first pipeline's chunks. Mutated in place with this pipeline's docs.
    """
    kind = ingestion.kind
    if kind not in registry.PIPELINES:
        raise ValueError(f"Unknown ingestion kind={kind!r}. Registered: {registry.names()}")

    logger.log(
        f"orchestrator: ingestion={ingestion.id} kind={kind} "
        f"data_source={ingestion.data_source_id} "
        f"share_prepared_docs={ingestion.share_prepared_docs}",
        run_id=run_id,
        workspace_id=workspace_id,
        ingestion_id=ingestion.id,
        data_source_id=ingestion.data_source_id,
    )

    collection_id, classification = runtime_settings_for_ingestion(
        ingestion, config,
    )

    ctx: dict[str, Any] = {
        "data_source_id": ingestion.data_source_id,
        "ingestion_id": ingestion.id,
        "ingestion": ingestion,
        "ingestion_config": config,
        "collection_id": collection_id,
        "classification": classification,
        # Run identity threaded into log rows. pipeline_id is the ingestion
        # driving this run; run_id/workspace_id come from the trigger.
        "run_id": run_id,
        "pipeline_id": ingestion.id,
        "workspace_id": workspace_id,
    }

    # Tabular owns its own fetch/parse path — it doesn't share the
    # text-shaped PreparedDoc abstraction. Hand it an empty list and let
    # the consumer drive directly off ctx["ingestion_config"]["tables"].
    if kind == "tabular":
        return await registry.PIPELINES[kind]([], ctx)

    prepared: list[PreparedDoc] = await prepare_data_source(
        ingestion.data_source_id,
        ingestion=ingestion,
        ingestion_config=config,
        collection_id=collection_id,
        classification=classification,
        same_run_document_ids=run_document_ids,
        ingestion_policy_override="reingest" if force_reingest else None,
        run_id=run_id,
        pipeline_id=ingestion.id,
        workspace_id=workspace_id,
    )
    run_document_ids.update(p.document_id for p in prepared)

    if not prepared:
        logger.log(
            f"orchestrator: nothing prepared for ingestion={ingestion.id} kind={kind}",
            run_id=run_id,
            workspace_id=workspace_id,
            ingestion_id=ingestion.id,
            data_source_id=ingestion.data_source_id,
        )
        return {"skipped": "no prepared docs"}

    return await registry.PIPELINES[kind](prepared, ctx)


async def run_pipelines(
    data_source_id: uuid.UUID,
    *,
    run_id: uuid.UUID,
    workspace_id: uuid.UUID | None = None,
    force_reingest: bool = False,
) -> OrchestratorResult:
    """Run all ingestions configured on ``data_source_id``.

    ``force_reingest=True`` overrides every pipeline's ingestion_policy to
    'reingest' for THIS run only (the persisted policy is untouched) — used
    when actualizing an experiment champion whose chunker config changed, so
    the live index is rebuilt with the new settings.

    Cardinality semantics:
      0 ingestions  → ValueError (caller should have 409'd)
      1 ingestion   → run it
      2 ingestions  → run RAG first, then graph (sequential).
                      Graph's prepare uses the existing
                      (data_source_id, source_uri, source_hash) lookup,
                      so it reuses the Documents RAG just produced when
                      ``share_prepared_docs=true`` and the hashes match.
    """
    ingestions = await _load_ingestions_for_data_source(data_source_id)
    if not ingestions:
        raise ValueError(
            f"No Ingestion configured for data_source {data_source_id}. "
            "Create one via POST /ingestions before triggering ingest."
        )

    pipelines_run: list[str] = []
    results: dict[str, Any] = {}
    prepared_count = 0
    # Document ids registered/reused by pipelines earlier in this run —
    # protects them from a later sibling pipeline's 'reingest' deletion.
    run_document_ids: set[uuid.UUID] = set()
    # Data-level pipeline failures collected across the loop. Every pipeline is
    # still attempted (and logged) before we raise, so one failure doesn't hide
    # the outcome of the others.
    failures: list[dict[str, Any]] = []

    for ingestion, ingestion_config in ingestions:
        try:
            outcome = await _run_for_ingestion(
                ingestion, ingestion_config,
                run_id=run_id, workspace_id=workspace_id,
                run_document_ids=run_document_ids,
                force_reingest=force_reingest,
            )
        except Exception as exc:  # noqa: BLE001
            logger.log(
                f"pipeline {ingestion.kind} failed for ingestion={ingestion.id}: {exc!r}",
                level="error",
                run_id=run_id,
                workspace_id=workspace_id,
                ingestion_id=ingestion.id,
                data_source_id=data_source_id,
            )
            results[ingestion.kind] = {"error": str(exc)}
            failures.append(
                {
                    "pipeline": ingestion.kind,
                    "ingestion_id": str(ingestion.id),
                    "error": str(exc),
                }
            )
        else:
            results[ingestion.kind] = outcome
            if isinstance(outcome, dict):
                prepared_count = max(
                    prepared_count,
                    int(outcome.get("documents_indexed", 0))
                    or int(outcome.get("documents_processed", 0)),
                )
        pipelines_run.append(ingestion.kind)

    logger.log(
        f"orchestrator done: data_source={data_source_id} "
        f"pipelines_run={pipelines_run} failures={len(failures)}",
        level="error" if failures else "info",
        run_id=run_id,
        workspace_id=workspace_id,
        data_source_id=data_source_id,
    )
    result = OrchestratorResult(
        data_source_id=data_source_id,
        pipelines_run=pipelines_run,
        prepared_count=prepared_count,
        results=results,
    )

    # Data-level failure → surface it to the caller (Prefect flow marks the run
    # Failed; the API background task catches and logs). Structural crashes
    # inside a pipeline already propagate as their own exception types; this
    # covers the "pipeline ran but the ingestion itself had issues" case.
    if failures:
        raise IngestionRunError(
            run_id=run_id,
            data_source_id=data_source_id,
            failures=failures,
            result=result,
        )

    return result


async def run_rag_ingestion_variant(
    data_source_id: uuid.UUID,
    *,
    config_override: dict[str, Any],
    scratch_collection_id: uuid.UUID,
    max_items: int | None = None,
) -> dict[str, Any]:
    """Re-ingest the RAG pipeline of a data source into a SCRATCH collection
    with an overridden ingestion config (e.g. a different chunker), for an
    experiment ingestion variant.

    Only the ``rag`` ingestion is re-run — chunking/embedding variants are a
    RAG concern. The live collection is never touched: documents + chunks are
    written under ``scratch_collection_id`` and torn down by the caller after
    the trial. ``max_items`` bounds the doc subset (experiment-level fixed
    set) so a variant re-embeds tens, not thousands, of documents.

    Returns the consumer stats dict, or ``{"skipped": ...}`` when there is no
    rag ingestion / nothing prepared.
    """
    ingestions = await _load_ingestions_for_data_source(data_source_id)
    rag_pair = next(((ing, cfg) for ing, cfg in ingestions if ing.kind == "rag"), None)
    if rag_pair is None:
        return {"skipped": "no rag ingestion on data source"}
    ingestion, base_config = rag_pair

    # Merge the override on top of the live config, then force the scratch
    # collection so prepare + consumer write into the isolated index.
    config = {**base_config, **(config_override or {})}
    config["collection_id"] = str(scratch_collection_id)

    _, classification = runtime_settings_for_ingestion(ingestion, config)

    # Experiment scratch runs have no Prefect flow; mint a run_id so the
    # variant's log rows are still grouped and attributable.
    run_id = uuid.uuid4()

    prepared: list[PreparedDoc] = await prepare_data_source(
        data_source_id,
        ingestion=ingestion,
        ingestion_config=config,
        collection_id=scratch_collection_id,
        classification=classification,
        max_items=max_items,
        collection_scoped_dedup=True,  # isolate from the live collection's docs
        run_id=run_id,
        pipeline_id=ingestion.id,
        workspace_id=None,
    )
    if not prepared:
        return {"skipped": "no prepared docs"}

    ctx: dict[str, Any] = {
        "data_source_id": data_source_id,
        "ingestion_id": ingestion.id,
        "ingestion": ingestion,
        "ingestion_config": config,
        "collection_id": scratch_collection_id,
        "classification": classification,
        "run_id": run_id,
        "pipeline_id": ingestion.id,
        "workspace_id": None,
    }
    return await registry.PIPELINES["rag"](prepared, ctx)
