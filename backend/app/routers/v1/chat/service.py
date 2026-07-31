import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ....agent import status_bus
from ....agent.attachments import process_attachments
from ....agent.classifier import classify_query
from ....agent.runner import AgentResult, run_agent
from ....agent.system_prompt import assemble_workspace_system_prompt
from ....agent.workflow import run_workflow
from ....orm.models.conversation import Thread, ThreadMessage
from ....orm.models.workspace import Workspace
from ....orm.pydantic.agent import ChatAttachment
from ....orm.repository import database as repo
from .artifacts import extraction_filename, save_artifact_quietly

from app.core.config import get_settings
from app.core.logger import get_logger
logger = get_logger("CHAT/SERVICE")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_workspace_or_404(db: AsyncSession, workspace_id: uuid.UUID) -> Workspace:
    result = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return row


# Builder/admin tiers (Admin=1, ML Engineer=2, Data Engineer=3) may use an
# unpublished workspace — they need to test it before publishing. Consumers
# (clearance 4+) only get published workspaces.
_BUILDER_MAX_CLEARANCE = 3


async def assert_workspace_accessible(
    db: AsyncSession, workspace_id: uuid.UUID, current_user: dict[str, Any],
) -> Workspace:
    """404 if the workspace doesn't exist; 403 if a consumer tries to reach an
    unpublished one. Builders/admins bypass the publish gate."""
    ws = await _get_workspace_or_404(db, workspace_id)
    clearance = current_user.get("clearance_level")
    is_builder = clearance is not None and int(clearance) <= _BUILDER_MAX_CLEARANCE
    if not is_builder and ws.published_at is None:
        raise HTTPException(status_code=403, detail="This workspace is not published.")
    return ws


async def _get_thread_or_404(db: AsyncSession, thread_id: uuid.UUID) -> Thread:
    result = await db.execute(select(Thread).where(Thread.id == thread_id))
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Thread not found")
    return row


# ---------------------------------------------------------------------------
# Thread service
# ---------------------------------------------------------------------------

async def create_thread(
    db: AsyncSession,
    *,
    label: str,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID | None,
    last_used_llm_provider_id: uuid.UUID | None,
) -> Thread:
    await _get_workspace_or_404(db, workspace_id)

    row = Thread(
        label=label,
        workspace_id=workspace_id,
        user_id=user_id,
        last_used_llm_provider_id=last_used_llm_provider_id,
    )
    db.add(row)
    await db.flush()

    system_text = await assemble_workspace_system_prompt(db, workspace_id)
    if system_text:
        db.add(ThreadMessage(
            thread_id=row.id,
            role="system",
            content=system_text,
            turn_ord=0,
        ))

    await db.commit()
    await db.refresh(row)
    return row


async def list_threads(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> list[Thread]:
    await _get_workspace_or_404(db, workspace_id)
    result = await db.execute(
        select(Thread)
        .where(Thread.workspace_id == workspace_id)
        .order_by(Thread.last_used.desc())
    )
    return list(result.scalars().all())


async def list_threads_for_user(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    user_id: uuid.UUID,
) -> list[Thread]:
    """Threads in the given workspace created by the given user. Backs the
    consumer dashboard's session list — each consumer only sees their own
    conversations, not the entire workspace transcript."""
    await _get_workspace_or_404(db, workspace_id)
    result = await db.execute(
        select(Thread)
        .where(Thread.workspace_id == workspace_id)
        .where(Thread.user_id == user_id)
        .order_by(Thread.last_used.desc())
    )
    return list(result.scalars().all())


async def get_thread(db: AsyncSession, thread_id: uuid.UUID) -> Thread:
    return await _get_thread_or_404(db, thread_id)


async def update_thread(
    db: AsyncSession,
    thread_id: uuid.UUID,
    *,
    label: str | None,
    last_used_llm_provider_id: uuid.UUID | None,
) -> Thread:
    row = await _get_thread_or_404(db, thread_id)

    if label is not None:
        row.label = label
    if last_used_llm_provider_id is not None:
        row.last_used_llm_provider_id = last_used_llm_provider_id

    await db.commit()
    await db.refresh(row)
    return row


# Forks copy at most this many trailing visible turns — same window the
# toy box works with (see app/orm/pydantic/toybox.py).
FORK_MAX_TURNS = 20


async def fork_thread(
    db: AsyncSession,
    thread_id: uuid.UUID,
    *,
    current_user: dict[str, Any],
) -> Thread:
    """Fork a thread: a new thread in the same workspace, pre-seeded with a
    copy of the last ``FORK_MAX_TURNS`` visible (user/assistant) messages.

    Tool rows, system prompts, and empty assistant placeholders are not
    copied — the fork carries the conversation as the user saw it. The fork
    belongs to the caller."""
    source = await _get_thread_or_404(db, thread_id)
    await assert_workspace_accessible(db, source.workspace_id, current_user)

    rows = await list_thread_messages(db, source.id)
    visible = [
        m for m in rows
        if m.role in ("user", "assistant") and (m.content or "").strip()
    ]
    if not visible:
        raise HTTPException(
            status_code=400,
            detail="Nothing to fork yet — this chat has no messages.",
        )
    tail = visible[-FORK_MAX_TURNS:]

    fork = Thread(
        label=f"Fork · {source.label}"[:255],
        workspace_id=source.workspace_id,
        user_id=uuid.UUID(current_user["sub"]),
        last_used_llm_provider_id=source.last_used_llm_provider_id,
    )
    db.add(fork)
    await db.flush()
    # All copies share one commit timestamp; turn_ord preserves their order
    # (the thread sequence is ORDER BY created_at, turn_ord).
    for i, m in enumerate(tail):
        db.add(ThreadMessage(
            thread_id=fork.id,
            role=m.role,
            content=m.content,
            content_enhanced=m.content_enhanced,
            llm_provider_id=m.llm_provider_id,
            turn_ord=i,
        ))
    await db.commit()
    await db.refresh(fork)
    return fork


async def delete_thread(db: AsyncSession, thread_id: uuid.UUID) -> None:
    row = await _get_thread_or_404(db, thread_id)
    await db.execute(delete(ThreadMessage).where(ThreadMessage.thread_id == thread_id))
    await db.delete(row)
    await db.commit()


# ---------------------------------------------------------------------------
# Agentic chat
# ---------------------------------------------------------------------------

async def run_thread_chat(
    db: AsyncSession,
    thread_id: uuid.UUID,
    *,
    query: str,
    llm_provider_id: uuid.UUID | None,
    current_user: dict[str, Any],
    attachments: list[ChatAttachment] | None = None,
) -> AgentResult:
    logger.log(
        f"Running thread chat for thread {thread_id} with query '{query}' and LLM provider {llm_provider_id}",
        thread_id=thread_id,
    )
    thread = await _get_thread_or_404(db, thread_id)
    # Block a consumer from chatting in a now-unpublished workspace.
    await assert_workspace_accessible(db, thread.workspace_id, current_user)

    # Validate + convert uploads before any routing/LLM spend. The plain
    # ``query`` keeps driving the classifier, guardrails and retrieval; the
    # extracted document text and image parts ride along to the runner.
    processed = process_attachments(attachments)

    # Extracted attachment text also lands in the "My Artifacts" grid,
    # alongside the toy-box outputs. Best-effort: never blocks the turn.
    for name, text in processed.extracted_texts:
        await save_artifact_quietly(
            db,
            user_id=uuid.UUID(current_user["sub"]),
            workspace_id=thread.workspace_id,
            thread_id=thread.id,
            source="attachment",
            filename=extraction_filename(name),
            mime="text/plain; charset=utf-8",
            payload=text.encode("utf-8"),
        )

    workspace = await repo.get_workspace_by_id(db, thread.workspace_id)
    ws_config = (
        await repo.get_latest_workspace_config_dict(db, workspace.id)
        if workspace
        else {}
    )
    router_enabled = bool(ws_config.get("query_router_enabled", False))

    path: str = "agent"
    classifier_used = False
    if router_enabled and workspace is not None:
        status_bus.emit(thread_id, {"type": "status", "text": "Routing…"})
        http_timeout = float(ws_config.get("agent_http_timeout", get_settings().agent_http_timeout))
        path = await classify_query(
            db,
            workspace=workspace,
            user_query=query,
            http_timeout=http_timeout,
        )
        classifier_used = True

    if classifier_used:
        logger.log(
            f"chat path=>{path.upper()} (classifier=on) thread={thread_id} "
            f"query={query!r}"
        )
    else:
        logger.log(
            f"chat path=>AGENT (classifier=off, default) thread={thread_id} "
            f"query={query!r}"
        )

    # Only persist the routing decision when the classifier actually ran.
    # When the router is disabled, we still default to the agent loop but
    # leave retrieval_path NULL so observability can distinguish
    # "classifier off" from "classifier chose agent".
    persisted_path = path if classifier_used else None
    runner_fn = run_workflow if path == "workflow" else run_agent
    return await runner_fn(
        db,
        thread_id=thread_id,
        user_query=query,
        current_user=current_user,
        override_llm_provider_id=llm_provider_id,
        retrieval_path=persisted_path,
        attachment_suffix=processed.content_suffix,
        attachment_image_parts=processed.image_parts,
    )


async def list_thread_messages(
    db: AsyncSession, thread_id: uuid.UUID,
) -> list[ThreadMessage]:
    await _get_thread_or_404(db, thread_id)
    result = await db.execute(
        select(ThreadMessage)
        .where(ThreadMessage.thread_id == thread_id)
        .order_by(ThreadMessage.turn_ord.asc(), ThreadMessage.created_at.asc())
    )
    return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Per-turn stats / feedback
# ---------------------------------------------------------------------------

async def get_stats_for_message(
    db: AsyncSession, message_id: uuid.UUID,
):
    row = await repo.get_thread_stats_by_assistant_message_id(db, message_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No stats recorded for this message")
    return row


async def list_ratings_for_thread(
    db: AsyncSession, thread_id: uuid.UUID,
) -> dict[str, int | None]:
    """Return ``{ assistant_message_id: user_rating }`` so the UI can rehydrate
    rating state when a thread is opened. Keys are stringified UUIDs for JSON.
    """
    await _get_thread_or_404(db, thread_id)
    raw = await repo.list_thread_ratings(db, thread_id)
    return {str(mid): rating for mid, rating in raw.items()}


async def summarize_workspace_stats_for_user(
    db: AsyncSession, *, user_id: uuid.UUID,
) -> list[dict[str, Any]]:
    """Per-workspace averaged turn stats across the user's own threads. Backs
    the playground lane's per-agent overview. Workspaces with no recorded
    turns are simply absent from the list."""
    summary = await repo.get_workspace_stats_summary_for_user(db, user_id=user_id)
    return [{"workspace_id": ws_id, **agg} for ws_id, agg in summary.items()]


async def update_message_rating(
    db: AsyncSession, message_id: uuid.UUID, *, rating: int | None,
):
    if rating is not None and rating not in (0, 1):
        raise HTTPException(status_code=400, detail="user_rating must be 0, 1, or null")
    row = await repo.set_thread_stats_user_rating(
        db, assistant_message_id=message_id, rating=rating,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="No stats recorded for this message")
    await db.commit()
    return row


async def clear_thread_messages(db: AsyncSession, thread_id: uuid.UUID) -> int:
    """Wipe every ThreadMessage in a thread; keep the Thread row + its stats."""
    await _get_thread_or_404(db, thread_id)
    removed = await repo.delete_thread_messages(db, thread_id)
    await db.commit()
    return removed
