"""The agent loop.

Given a workspace + thread + user query, assemble the system prompt, tools and
message history, then run a bounded LLM tool-calling loop until the LLM stops
asking for tool calls (or we hit ``agent_max_iters``).

Persists every step as ``ThreadMessage`` rows so reloading a thread reproduces
the full conversation including tool calls and tool results.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import get_settings
from ..llm.base import GenerationParams, LLMClient, LLMProviderError, LLMResponse
from ..llm.factory import build_completion_client
from ..orm.models.conversation import ThreadMessage
from . import experiment_overrides
from . import status_bus
from .thread_store import PROD_THREAD_STORE, ThreadStore
from ..orm.models.llm import LlmProvider
from ..orm.models.workspace import Workspace
from ..orm.repository import database as repo
from . import retrievers  # noqa: F401  # side-effect: register built-in retrievers
from .attachments import attach_images_to_last_user_message
from .guardrails import refusal_text, run_guardrail
from .memory import compact_history
from .retriever import (
    Contribution,
    RetrievalContext,
    active_retriever_kinds,
    build_overrides_from_workspace_config,
    get_retriever,
)
from .skills import build_workspace_skill_tools
from .system_prompt import assemble_workspace_system_prompt
from .tool import ToolContext, ToolRegistry
from ..mlflow.autolog import (
    log_compaction,
    log_guardrail,
    log_llm_call,
    log_query,
    log_retrieval,
    log_tool_invocation,
)
from ..mlflow.tracer import trace_chat_turn

from app.core.logger import get_logger
logger = get_logger("AGENT/RUNNER")

@dataclass
class ToolInvocation:
    tool_call_id: str
    name: str
    arguments: dict[str, Any]
    result: str
    error: str | None = None


@dataclass
class AgentResult:
    final_message_id: uuid.UUID
    response: str
    iterations: int
    tool_trace: list[ToolInvocation] = field(default_factory=list)
    path: str | None = None  # 'agent' | 'workflow' | None when classifier disabled


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def run_agent(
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
    # Multimodal turn extras (see app.agent.attachments): extracted document
    # text persisted with the user message, and image blocks for this turn's
    # LLM call. Guardrails/classifier/retrieval keep using the plain query.
    attachment_suffix: str = "",
    attachment_image_parts: list[dict[str, Any]] | None = None,
) -> AgentResult:
    logger.log(f"Running agent for thread {thread_id} with user query '{user_query}' and override LLM provider {override_llm_provider_id}")

    thread = await thread_store.get_thread(db, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    workspace = await repo.get_workspace_by_id(db, thread.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")

    # ``workspace_config_override`` lets the MLflow experiment orchestrator
    # run a turn against a trial's candidate config without mutating the live
    # workspace. When absent (the normal chat path) we read the active config.
    ws_config = (
        workspace_config_override
        if workspace_config_override is not None
        else await repo.get_latest_workspace_config_dict(db, workspace.id)
    )
    settings = get_settings()
    max_iters = int(ws_config.get("agent_max_iters", settings.agent_max_iters))
    http_timeout = float(ws_config.get("agent_http_timeout", settings.agent_http_timeout))
    generation = _generation_params(ws_config)

    # Input guardrail: short-circuit before retrieval / LLM call. We persist
    # both the user turn (so the thread shows what was asked) and a refusal
    # assistant turn (so the thread shows the gated response).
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
        path_label="agent",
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
                thread_store=thread_store,
            )

        llm_provider = await _resolve_llm_provider(
            db, workspace.id, override_llm_provider_id or thread.last_used_llm_provider_id,
        )

        logger.log(f"Resolved LLM provider: {llm_provider.name} (ID: {llm_provider.id}) provider key: {llm_provider.provider}")

        client = llm_client_override or build_completion_client(
            llm_provider, timeout=http_timeout,
        )

        logger.log(f"Built LLM client for provider {client}")

        retrieval_ctx = RetrievalContext(
            current_user=current_user,
            http_timeout=http_timeout,
            workspace_config=ws_config,
            overrides=build_overrides_from_workspace_config(ws_config),
        )
        status_bus.emit(thread_id, {"type": "status", "text": "Retrieving…"})
        contribution = await _collect_data_source_contributions(
            db, workspace, user_query, retrieval_ctx,
        )
        skill_tools = await build_workspace_skill_tools(
            db,
            workspace_id=workspace.id,
            enabled_skill_ids=experiment_overrides.enabled_skill_ids(ws_config),
        )
        log_retrieval(span, contribution=contribution)
        tool_registry = ToolRegistry(contribution.tools + skill_tools)
        # One-line audit so we can see exactly which tools (retriever + skill)
        # the LLM is offered this turn. If a SQL skill is wired to the
        # workspace, a `sql_query__<slug>` entry must appear here — if it
        # doesn't, the workspace_skill link isn't persisted or the skill's
        # identifier isn't 'sql'.
        logger.log(
            f"agent tools for workspace {workspace.id}: "
            f"retriever={[t.name for t in contribution.tools]} "
            f"skills={[t.name for t in skill_tools]}"
        )

        # Per-turn system block: workspace preambles (agent directives) come first
        # so they set the lens through which the LLM reads any retriever context.
        # An experiment trial may override the preamble via the injected config.
        if experiment_overrides.has_override(ws_config, "preamble"):
            preamble_text = experiment_overrides.override_text(ws_config, "preamble") or None
        else:
            preamble_rows = await repo.list_preamble_prompts_for_workspace(db, workspace.id)
            preamble_text = (
                "\n\n".join(p.prompt_text for p in preamble_rows) if preamble_rows else None
            )
        rag_context_parts = [
            part for part in (preamble_text, contribution.context_block) if part
        ]
        rag_context = "\n\n".join(rag_context_parts) if rag_context_parts else None
        tool_ctx = ToolContext(
            db=db,
            workspace_id=workspace.id,
            thread_id=thread_id,
            current_user=current_user,
            user_query=user_query,
            llm_client=client,
        )

        # Legacy-thread backfill: older threads (and brand-new ones for workspaces
        # whose prompt set was empty at creation) may not yet carry a role=system
        # row. Write one lazily the first time we run.
        await _ensure_system_message(db, thread_id, workspace.id, thread_store)

        # Base turn ordinal for this run.
        next_ord = await thread_store.last_turn_ord(db, thread_id)

        # Persist the user message first. content_enhanced carries the
        # rewritten/expanded query (when retrieval enhanced it), NULL otherwise.
        # Attachment document text is folded into content so follow-up turns
        # replay it from history without a schema change.
        user_msg = thread_store.new_message(
            thread_id=thread_id,
            role="user",
            content=user_query + attachment_suffix,
            content_enhanced=contribution.enhanced_query,
            turn_ord=next_ord,
        )
        db.add(user_msg)
        await db.flush()
        next_ord += 1

        # Load the full message history (inclusive of the just-added user turn)
        # and translate it into the normalised message shape for the LLM. Drop
        # prior-turn tool messages + content-less assistant tool-call rows; see
        # filter_history_for_replay. The all-rows view is kept for system-prompt
        # extraction.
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

        # Static workspace system prompt persisted on the thread (if any).
        static_system = next(
            (r.content for r in all_history_rows if r.role == "system"), ""
        )
        full_system_for_stats = "\n\n".join(
            part for part in (static_system, rag_context) if part
        )

        trace: list[ToolInvocation] = []
        final_message_id: uuid.UUID | None = None
        iterations = 0
        tokens_in_total = 0
        tokens_out_total = 0
        tool_call_names: list[str] = []

        for iteration in range(1, max_iters + 1):
            iterations = iteration
            if iteration == 1:
                status_bus.emit(thread_id, {"type": "status", "text": "Synthesizing…"})
            llm_started_at = time.monotonic()
            try:
                response: LLMResponse = await client.complete(
                    messages,
                    tools=tool_registry.schemas() or None,
                    system=rag_context,
                    generation=generation,
                )
            except LLMProviderError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            log_llm_call(
                span,
                iteration=iteration,
                response=response,
                latency_ms=(time.monotonic() - llm_started_at) * 1000.0,
                has_tool_calls=bool(response.tool_calls),
            )

            usage = (response.raw or {}).get("usage") or {}
            tokens_in_total += int(usage.get("prompt_tokens") or 0)
            tokens_out_total += int(usage.get("completion_tokens") or 0)

            assistant_row = thread_store.new_message(
                thread_id=thread_id,
                role="assistant",
                content=response.content or "",
                tool_calls=[
                    {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                    for tc in response.tool_calls
                ] or None,
                llm_provider_id=llm_provider.id,
                turn_ord=next_ord,
            )
            db.add(assistant_row)
            await db.flush()
            next_ord += 1
            final_message_id = assistant_row.id

            # Mirror this assistant message into our in-memory sequence.
            messages.append(_row_to_message(assistant_row))

            if not response.tool_calls:
                status_bus.emit(thread_id, {"type": "status", "text": "Done"})
                break

            for tc in response.tool_calls:
                tool_call_names.append(tc.name)
                # Friendly label: strip the workspace slug suffix (e.g.
                # "graph_lookup_entity__my-ds" → "graph_lookup_entity")
                label = tc.name.split("__")[0].replace("_", " ").title()
                status_bus.emit(thread_id, {"type": "tool_call", "name": tc.name, "label": label})
                tool = tool_registry.get(tc.name)
                tool_started_at = time.monotonic()
                if tool is None:
                    result_text = f"error: unknown tool '{tc.name}'"
                    error = result_text
                else:
                    try:
                        result_text = await tool.invoke(tc.arguments, tool_ctx)
                        error = None
                    except Exception as exc:  # noqa: BLE001
                        result_text = f"error: {exc}"
                        error = str(exc)
                log_tool_invocation(
                    span,
                    iteration=iteration,
                    tool_name=tc.name,
                    arguments=tc.arguments,
                    latency_ms=(time.monotonic() - tool_started_at) * 1000.0,
                    error=error,
                )

                trace.append(ToolInvocation(
                    tool_call_id=tc.id,
                    name=tc.name,
                    arguments=tc.arguments,
                    result=result_text,
                    error=error,
                ))

                tool_row = thread_store.new_message(
                    thread_id=thread_id,
                    role="tool",
                    content=result_text,
                    tool_call_id=tc.id,
                    tool_name=tc.name,
                    turn_ord=next_ord,
                )
                db.add(tool_row)
                await db.flush()
                next_ord += 1
                messages.append(_row_to_message(tool_row))
        # If we left the loop because we exhausted ``max_iters`` rather than
        # via the ``not response.tool_calls`` break, the last assistant row
        # still has ``tool_calls`` set but the matching tool replies will
        # never come back. Land softly instead of 502'ing the request:
        #
        # - Strip the unanswered tool_calls off the persisted row so a
        #   follow-up turn doesn't confuse the model (most providers reject
        #   an assistant message with tool_calls whose results aren't in
        #   the next user payload).
        # - If the model didn't produce any prose alongside its tool plan,
        #   substitute a short budget-exceeded note so the user gets *an*
        #   answer rather than a blank bubble.
        # - Keep the existing output-guardrail / stats / commit path
        #   unchanged so observability records the truncated turn.
        budget_exhausted = bool(response.tool_calls)
        if budget_exhausted:
            logger.log(
                f"agent: hit max_iters={max_iters} for thread={thread_id}; "
                "soft-landing with the last assistant turn.",
            )
            assistant_row.tool_calls = None
            existing = (response.content or "").strip()
            note = (
                f"(I hit the {max_iters}-step budget for this turn before I "
                "could finish using tools. Ask me to continue if you want "
                "me to keep going.)"
            )
            assistant_row.content = f"{existing}\n\n{note}" if existing else note
            response.content = assistant_row.content
            await db.flush()

        # Update thread.last_used_llm_provider_id so the UI picks the right default.
        thread.last_used_llm_provider_id = llm_provider.id

        # Output guardrail: if the gate trips, swap the persisted assistant
        # content for the refusal text. The original answer is discarded — we
        # don't want it to be discoverable via the thread.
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

        elapsed_ms = int((time.monotonic() - turn_started_at) * 1000)
        await repo.create_thread_stats(
            db,
            thread_id=thread_id,
            assistant_message_id=final_message_id,
            system_message=full_system_for_stats,
            user_query=user_query,
            user_query_enhanced=contribution.enhanced_query,
            assistant_answer=final_answer,
            retrieval_mode=contribution.retrieval_mode,
            retrieval_path=retrieval_path,
            tool_calls=tool_call_names,
            chunks_retrieved_vector=contribution.trace.get("vector") or [],
            chunks_retrieved_bm25=contribution.trace.get("bm25") or [],
            llm_provider_id=llm_provider.id,
            tokens_in=tokens_in_total,
            tokens_out=tokens_out_total,
            mlflow_run_id=span.run_id,
            mlflow_experiment_id=span.experiment_id,
            elapsed_ms=elapsed_ms,
        )

        await db.commit()

        assert final_message_id is not None
        return AgentResult(
            final_message_id=final_message_id,
            response=final_answer,
            iterations=iterations,
            tool_trace=trace,
            path="agent",
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _generation_params(ws_config: dict[str, Any]) -> GenerationParams | None:
    """Per-agent sampling overrides from the canvas AI-provider node
    (``config['generation']``). ``None`` when unset — the provider's own
    defaults then apply. Non-numeric junk is ignored per-field so one bad
    value can't take down the whole turn."""
    block = ws_config.get("generation")
    if not isinstance(block, dict):
        return None

    def _float(key: str) -> float | None:
        value = block.get(key)
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _int(key: str) -> int | None:
        value = block.get(key)
        if value in (None, ""):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    temperature = _float("temperature")
    top_p = _float("top_p")
    seed = _int("random_seed")
    max_tokens = _int("max_tokens")

    if temperature is None and top_p is None and seed is None and max_tokens is None:
        return None
    return GenerationParams(
        temperature=temperature, top_p=top_p, seed=seed, max_tokens=max_tokens
    )


async def _resolve_llm_provider(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    preferred_id: uuid.UUID | None,
) -> LlmProvider:
    # If the caller picked a specific provider, honour it — but it must be
    # linked to the workspace.
    if preferred_id is not None:
        link = await repo.get_workspace_llm_provider_link(
            db, workspace_id, preferred_id,
        )
        if link is not None:
            prov = await repo.get_llm_provider_by_id(db, preferred_id)
            if prov is not None:
                return prov

    # Workspace default.
    link = await repo.get_default_workspace_llm_provider_link(db, workspace_id)
    if link is None:
        link = await repo.get_any_workspace_llm_provider_link(db, workspace_id)
    if link is None:
        raise HTTPException(
            status_code=400,
            detail="Workspace has no linked LLM provider",
        )
    provider = await repo.get_llm_provider_by_id(db, link.llm_provider_id)
    if provider is None:
        raise HTTPException(status_code=400, detail="Linked LLM provider missing")
    return provider


async def _persist_guardrail_refusal(
    db: AsyncSession,
    *,
    thread_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_query: str,
    refusal: str,
    categories: list[str],
    path: str = "agent",
    thread_store: ThreadStore = PROD_THREAD_STORE,
) -> AgentResult:
    """Short-circuit a turn that tripped the input guardrail.

    Persists the user message + a canned assistant refusal so the thread
    reads naturally on reload, then returns an :class:`AgentResult` with
    zero iterations and no tool trace. ``path`` selects which execution
    path is recorded on the result — both ``run_agent`` and
    ``run_workflow`` call this helper, and the observability surface keys
    off the path label.
    """

    await _ensure_system_message(db, thread_id, workspace_id, thread_store)
    next_ord = await thread_store.last_turn_ord(db, thread_id)
    db.add(thread_store.new_message(
        thread_id=thread_id,
        role="user",
        content=user_query,
        turn_ord=next_ord,
    ))
    await db.flush()
    next_ord += 1
    assistant_row = thread_store.new_message(
        thread_id=thread_id,
        role="assistant",
        content=refusal,
        turn_ord=next_ord,
    )
    db.add(assistant_row)
    await db.flush()
    await db.commit()
    logger.log(
        f"input guardrail tripped thread={thread_id} path={path} "
        f"categories={categories}; turn short-circuited"
    )
    return AgentResult(
        final_message_id=assistant_row.id,
        response=refusal,
        iterations=0,
        tool_trace=[],
        path=path,
    )


async def _ensure_system_message(
    db: AsyncSession,
    thread_id: uuid.UUID,
    workspace_id: uuid.UUID,
    thread_store: ThreadStore = PROD_THREAD_STORE,
) -> None:
    """Write the workspace static system prompt as a role=system message
    at ``turn_ord=0`` if the thread doesn't already have one.

    New threads get this row at creation time (see ``service.create_thread``);
    this handles legacy threads and threads whose workspace had no prompts at
    creation time but has some now.
    """
    existing = await thread_store.get_system_message(db, thread_id)
    if existing is not None:
        return
    text_content = await assemble_workspace_system_prompt(db, workspace_id)
    if not text_content:
        return
    db.add(thread_store.new_message(
        thread_id=thread_id,
        role="system",
        content=text_content,
        turn_ord=0,
    ))
    await db.flush()


def merge_contribution(
    total: Contribution, part: Contribution, seen_modes: set[str],
) -> None:
    """Merge ``part`` into ``total`` in-place. Shared by agent + workflow."""
    total.tools.extend(part.tools)
    if part.context_block:
        total.context_block = (
            (total.context_block or "") + "\n\n" + part.context_block
        ).strip()
    for stream, hits in part.trace.items():
        total.trace.setdefault(stream, []).extend(hits)
    if part.enhanced_query:
        # Multiple data sources can each enhance the query; keep them all,
        # de-duplicated, so the persisted record reflects every variant used.
        existing = total.enhanced_query.split("\n") if total.enhanced_query else []
        combined = dict.fromkeys(existing + part.enhanced_query.split("\n"))
        total.enhanced_query = "\n".join(k for k in combined if k.strip())
    if part.retrieval_mode and part.retrieval_mode not in seen_modes:
        seen_modes.add(part.retrieval_mode)
        total.retrieval_mode = (
            f"{total.retrieval_mode},{part.retrieval_mode}"
            if total.retrieval_mode else part.retrieval_mode
        )


async def _collect_data_source_contributions(
    db: AsyncSession,
    workspace: Workspace,
    user_query: str,
    ctx: RetrievalContext,
) -> Contribution:
    total = Contribution()
    seen_modes: set[str] = set()
    # Retrieval only fires for kinds the builder canvas has configured in
    # workspace_config.retrieval. A linked data source whose ingestion kind
    # isn't represented there is inert.
    active_kinds = active_retriever_kinds(ctx.workspace_config)
    if not active_kinds:
        logger.log(
            f"no retrieval.<kind> blocks in workspace {workspace.id} config; "
            "skipping data-source retrieval"
        )
        return total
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
            c = await retriever.contribute(db, workspace, ds, ing, user_query, ctx)
            merge_contribution(total, c, seen_modes)
    return total


def _row_to_message(row: ThreadMessage) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": row.role, "content": row.content or ""}
    if row.tool_calls:
        msg["tool_calls"] = row.tool_calls
    if row.tool_call_id:
        msg["tool_call_id"] = row.tool_call_id
    if row.tool_name:
        msg["tool_name"] = row.tool_name
    return msg


def _rows_to_messages(rows: list[ThreadMessage]) -> list[dict[str, Any]]:
    return [_row_to_message(r) for r in rows]


def _is_visible_history_row(row: ThreadMessage) -> bool:
    """Predicate used when rebuilding the LLM-visible history at the start of
    a new turn.

    Drop:
      • ``role=tool`` rows — stale tool results from prior turns; the LLM only
        needs the final assistant answer for memory.
      • ``role=assistant`` rows with empty content — these are the
        intermediate "I'm calling a tool" turns from prior runs. Without their
        paired tool results (which we also dropped above), most providers
        reject the request.

    Keep ``role=user``, ``role=system``, and ``role=assistant`` rows that
    actually carry text. The current turn's in-loop tool-call pairing is
    unaffected because those rows are appended via ``messages.append`` after
    history is loaded.
    """
    if row.role == "tool":
        return False
    if row.role == "assistant" and not (row.content or "").strip():
        return False
    return True


def filter_history_for_replay(
    rows: list[ThreadMessage],
) -> list[ThreadMessage]:
    return [r for r in rows if _is_visible_history_row(r)]
