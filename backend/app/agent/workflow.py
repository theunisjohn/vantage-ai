"""Workflow chat path — parallel retriever fan-out, single synthesis call.

For structured/repeatable queries the LLM tool-calling loop is overkill: we
already know which retrievers exist, what they return, and the user just
wants the synthesized answer. This module:

1. Runs one shared NER pass on the query (LLM call #1).
2. Fans out every applicable retriever's ``direct_query`` in parallel,
   each in its own ``AsyncSession``.
3. Aggregates the contributions into a single system block (preamble +
   per-retriever context blocks).
4. Issues one synthesis call (LLM call #2). No tools.
5. Persists user/assistant ``ThreadMessage`` rows + ``ThreadStats`` with
   ``retrieval_mode='workflow:<aggregated>'``.

Returns the same :class:`AgentResult` shape as :func:`run_agent` so the
chat router doesn't care which path produced it.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logger import get_logger

from ..core.database import AsyncSessionLocal
from ..graph.tabular_mapping import TableMappingError, parse_mapping
from ..llm.base import LLMClient, LLMProviderError
from ..llm.factory import build_completion_client
from ..mlflow.autolog import (
    log_compaction,
    log_llm_call,
    log_query,
    log_retrieval,
    log_workflow_task,
)
from ..mlflow.tracer import trace_chat_turn
from ..orm.models.conversation import ThreadMessage
from . import experiment_overrides
from . import status_bus
from .thread_store import PROD_THREAD_STORE, ThreadStore
from ..orm.repository import database as repo
from .extract import ExtractedSignals, extract_query_signals
from .retriever import (
    Contribution,
    RetrievalContext,
    active_retriever_kinds,
    build_overrides_from_workspace_config,
    get_retriever,
)
from .attachments import attach_images_to_last_user_message
from .guardrails import refusal_text, run_guardrail
from .memory import compact_history
from .runner import (
    AgentResult,
    _ensure_system_message,
    _persist_guardrail_refusal,
    _resolve_llm_provider,
    _rows_to_messages,
    filter_history_for_replay,
    merge_contribution,
)
from ..mlflow.autolog import log_guardrail

logger = get_logger("AGENT/WORKFLOW")


async def run_workflow(
    db: AsyncSession,
    *,
    thread_id: uuid.UUID,
    user_query: str,
    current_user: dict[str, Any],
    override_llm_provider_id: uuid.UUID | None = None,
    llm_client_override: LLMClient | None = None,
    retrieval_path: str | None = None,
    workspace_config_override: dict[str, Any] | None = None,
    thread_store: ThreadStore = PROD_THREAD_STORE,
    # Multimodal turn extras — same contract as run_agent (see
    # app.agent.attachments).
    attachment_suffix: str = "",
    attachment_image_parts: list[dict[str, Any]] | None = None,
) -> AgentResult:
    logger.log(
        f"running workflow (with guardrails) for thread {thread_id} "
        f"query={user_query!r}"
    )

    thread = await thread_store.get_thread(db, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    workspace = await repo.get_workspace_by_id(db, thread.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")

    # See run_agent: an experiment trial injects its candidate config here so
    # the live workspace config is never touched during a run.
    ws_config = (
        workspace_config_override
        if workspace_config_override is not None
        else await repo.get_latest_workspace_config_dict(db, workspace.id)
    )
    http_timeout = float(ws_config.get("agent_http_timeout", get_settings().agent_http_timeout))

    # Input guardrail: short-circuit before NER + retrieval fan-out. The
    # agent path does this too — workflow used to skip it, which let any
    # query that the classifier routed here bypass the gate entirely. Match
    # the agent behaviour: run it before the LLM does any work, and persist
    # a refusal turn so the thread reads naturally on reload.
    input_decision = await run_guardrail(
        db,
        workspace_config=ws_config,
        direction="input",
        user_message=user_query,
        http_timeout=http_timeout,
    )

    turn_started_at = time.monotonic()
    async with trace_chat_turn(
        workspace_id=workspace.id,
        thread_id=thread_id,
        workspace_config=ws_config,
        path_label="workflow",
    ) as span:
        log_query(span, user_query=user_query)
        log_guardrail(span, direction="input", decision=input_decision)

        if input_decision is not None and not input_decision.allowed:
            return await _persist_guardrail_refusal(
                db,
                thread_id=thread_id,
                workspace_id=workspace.id,
                user_query=user_query,
                refusal=refusal_text(ws_config, "input"),
                categories=input_decision.categories,
                path="workflow",
                thread_store=thread_store,
            )

        llm_provider = await _resolve_llm_provider(
            db, workspace.id, override_llm_provider_id or thread.last_used_llm_provider_id,
        )
        client = llm_client_override or build_completion_client(
            llm_provider, timeout=http_timeout,
        )

        retrieval_ctx = RetrievalContext(
            current_user=current_user,
            http_timeout=http_timeout,
            workspace_config=ws_config,
            overrides=build_overrides_from_workspace_config(ws_config),
        )

        # 1. Build work-units and discover known tabular labels in one pass.
        # Same gate as the agent path: only ingestion kinds whose retriever
        # block lives in workspace_config.retrieval are considered active.
        active_kinds = active_retriever_kinds(ws_config)
        units: list[tuple[Any, Any, Any]] = []  # (retriever, datasource, ingestion)
        known_labels: set[str] = set()
        if active_kinds:
            for link in await repo.list_workspace_data_source_links(db, workspace.id):
                ds = await repo.get_data_source_by_id(db, link.data_source_id)
                if ds is None:
                    continue
                for ing in await repo.list_ingestions_by_data_source_id(db, ds.id):
                    if ing.kind not in active_kinds:
                        continue
                    retriever = get_retriever(ing.kind)
                    if retriever is None:
                        continue
                    units.append((retriever, ds, ing))
                    if ing.kind == "tabular":
                        try:
                            ing_config = await repo.get_latest_ingestion_config_dict(db, ing.id)
                            mapping = parse_mapping(ing_config.get("tables"))
                            known_labels.update(spec.label for spec in mapping.tables.values())
                        except TableMappingError:
                            pass
        else:
            logger.log(
                f"no retrieval.<kind> blocks in workspace {workspace.id} config; "
                "workflow path will run with empty retrieval"
            )

        # 2. NER + PK extraction (one shared pass, LLM call #1).
        status_bus.emit(thread_id, {"type": "status", "text": "Analyzing question…"})
        ner_started_at = time.monotonic()
        signals: ExtractedSignals = await extract_query_signals(
            user_query, client, ws_config, known_labels=sorted(known_labels),
        )
        log_llm_call(
            span,
            iteration=1,
            response=type("Stub", (), {"raw": {}, "tool_calls": []})(),
            latency_ms=(time.monotonic() - ner_started_at) * 1000.0,
            has_tool_calls=False,
        )
        logger.log(
            f"workflow signals: entities={signals.entity_names} pks={signals.pk_hits}"
        )

        # 3. Fan-out — each task gets its own AsyncSession.
        _KIND_LABELS = {
            "rag": "Searching documents",
            "graph": "Searching knowledge graph",
            "tabular": "Searching records",
        }
        async def one(retriever, ds, ing) -> Contribution:
            start = asyncio.get_event_loop().time()
            status_bus.emit(thread_id, {
                "type": "tool_call",
                "name": f"{retriever.kind}__{ds.name}",
                "label": f"{_KIND_LABELS.get(retriever.kind, retriever.kind.title())} · {ds.name}",
            })
            logger.log(f"workflow retriever start ds={ds.name} kind={retriever.kind}")
            async with AsyncSessionLocal() as task_db:
                try:
                    result = await retriever.direct_query(
                        task_db, workspace, ds, ing, user_query, signals, retrieval_ctx,
                    )
                finally:
                    elapsed = asyncio.get_event_loop().time() - start
                    logger.log(
                        f"workflow retriever end   ds={ds.name} kind={retriever.kind} "
                        f"t={elapsed:.3f}s"
                    )
            return result

        if units:
            unit_started = [asyncio.get_event_loop().time() for _ in units]
            results = await asyncio.gather(
                *(one(r, d, i) for (r, d, i) in units),
                return_exceptions=True,
            )
            for res, (r, d, _i), start_ts in zip(results, units, unit_started):
                log_workflow_task(
                    span,
                    kind=r.kind,
                    data_source_name=d.name,
                    latency_ms=(asyncio.get_event_loop().time() - start_ts) * 1000.0,
                    error=isinstance(res, BaseException),
                )
        else:
            results = []

        # 4. Aggregate.
        total = Contribution()
        seen_modes: set[str] = set()
        for res, (r, d, _i) in zip(results, units):
            if isinstance(res, BaseException):
                logger.log(
                    f"workflow retriever failed kind={r.kind} ds={d.name}: {res!r}"
                )
                continue
            merge_contribution(total, res, seen_modes)
        log_retrieval(span, contribution=total)

        # 5. Assemble system block: preamble + retriever context.
        if experiment_overrides.has_override(ws_config, "preamble"):
            preamble_text = experiment_overrides.override_text(ws_config, "preamble") or None
        else:
            preamble_rows = await repo.list_preamble_prompts_for_workspace(db, workspace.id)
            preamble_text = (
                "\n\n".join(p.prompt_text for p in preamble_rows) if preamble_rows else None
            )
        system_parts = [p for p in (preamble_text, total.context_block) if p]
        system_block = "\n\n".join(system_parts) if system_parts else None

        # 6. Persist user message; legacy backfill of static system row.
        await _ensure_system_message(db, thread_id, workspace.id, thread_store)
        next_ord = await thread_store.last_turn_ord(db, thread_id)
        user_msg = thread_store.new_message(
            thread_id=thread_id,
            role="user",
            content=user_query + attachment_suffix,
            content_enhanced=total.enhanced_query,
            turn_ord=next_ord,
        )
        db.add(user_msg)
        await db.flush()
        next_ord += 1

        # Drop prior-turn tool messages + content-less assistant tool-call rows
        # so the LLM only sees the user/assistant transcript on replay. The
        # all-rows view is kept for system-prompt extraction.
        all_history_rows = await thread_store.list_messages(db, thread_id)
        history_rows = filter_history_for_replay(all_history_rows)
        messages = _rows_to_messages(history_rows)

        # Apply hard-cap + (when the memory skill is wired) summarising soft-cap.
        # rows/messages must stay parallel — pass the same filtered list.
        compaction = await compact_history(
            db,
            thread_id=thread_id,
            workspace_id=workspace.id,
            rows=history_rows,
            messages=messages,
            workspace_config=ws_config,
            chat_client=client,
            thread_store=thread_store,
        )
        messages = compaction.messages
        log_compaction(span, compaction=compaction)

        # Attach uploaded images to this turn's user message — after
        # compaction so the summariser only ever sees plain-string content.
        attach_images_to_last_user_message(messages, attachment_image_parts or [])

        # 7. Synthesis — one LLM call, no tools.
        status_bus.emit(thread_id, {"type": "status", "text": "Synthesizing…"})
        synth_started_at = time.monotonic()
        try:
            response = await client.complete(messages, system=system_block)
        except LLMProviderError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        log_llm_call(
            span,
            iteration=2,
            response=response,
            latency_ms=(time.monotonic() - synth_started_at) * 1000.0,
            has_tool_calls=False,
        )

        # 8. Persist assistant message.
        assistant_row = thread_store.new_message(
            thread_id=thread_id,
            role="assistant",
            content=response.content or "",
            llm_provider_id=llm_provider.id,
            turn_ord=next_ord,
        )
        db.add(assistant_row)
        await db.flush()

        # Output guardrail: same pattern as the agent path — if the gate
        # trips, swap the persisted assistant content for the refusal text
        # before commit so the original answer never lands in the thread.
        output_decision = await run_guardrail(
            db,
            workspace_config=ws_config,
            direction="output",
            user_message=user_query,
            assistant_message=response.content or "",
            http_timeout=http_timeout,
        )
        log_guardrail(span, direction="output", decision=output_decision)
        final_answer = response.content or ""
        if output_decision is not None and not output_decision.allowed:
            final_answer = refusal_text(ws_config, "output")
            assistant_row.content = final_answer
            await db.flush()

        # 9. Persist stats.
        static_system = next(
            (r.content for r in all_history_rows if r.role == "system"), ""
        )
        full_system = "\n\n".join(p for p in (static_system, system_block) if p)
        usage = (response.raw or {}).get("usage") or {}
        aggregated_mode = total.retrieval_mode or ""
        retrieval_mode = (
            f"workflow:{aggregated_mode}" if aggregated_mode else "workflow"
        )

        thread.last_used_llm_provider_id = llm_provider.id
        elapsed_ms = int((time.monotonic() - turn_started_at) * 1000)
        await repo.create_thread_stats(
            db,
            thread_id=thread_id,
            assistant_message_id=assistant_row.id,
            system_message=full_system,
            user_query=user_query,
            user_query_enhanced=total.enhanced_query,
            assistant_answer=final_answer,
            retrieval_mode=retrieval_mode,
            retrieval_path=retrieval_path,
            tool_calls=[],
            chunks_retrieved_vector=total.trace.get("vector") or [],
            chunks_retrieved_bm25=total.trace.get("bm25") or [],
            llm_provider_id=llm_provider.id,
            tokens_in=int(usage.get("prompt_tokens") or 0),
            tokens_out=int(usage.get("completion_tokens") or 0),
            mlflow_run_id=span.run_id,
            mlflow_experiment_id=span.experiment_id,
            elapsed_ms=elapsed_ms,
        )
        await db.commit()

        return AgentResult(
            final_message_id=assistant_row.id,
            response=final_answer,
            iterations=1,
            tool_trace=[],
            path="workflow",
        )
