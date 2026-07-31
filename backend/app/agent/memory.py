"""Thread-history compaction for the agent loop.

Two independent caps work together — both expressed in *messages* (i.e.
trimmable rows: anything that isn't the static ``role=system`` prompt at
``turn_ord=0`` or the rolling memory-summary row):

* **Hard cap** — ``workspace_config.agent_max_history_messages``. When the
  trimmable history exceeds this many messages, the oldest ones are dropped.
  No LLM call, predictable cost. ``None``/``0``/missing means unlimited.

* **Soft cap (Extended Memory skill)** — when the workspace has a skill with
  ``identifier='memory'``, its ``config.message_threshold`` is the same kind
  of message-count cap, but with a different consequence: the overflow is
  first summarised into a persisted ``role=system`` ``ThreadMessage`` (marked
  with ``tool_name='memory_summary'``) before the dropped rows are removed
  from the LLM's view. The summary is rewritten in place on subsequent
  compactions so it grows with the thread instead of leaving stale snippets
  behind. Summarisation uses the agent's current chat client — same model,
  same auth, no extra config.

When both caps are set, the effective cap is ``min(hard, soft)``. The skill's
presence is what decides *whether* to summarise; the message count decides
*how many* rows are trimmed.

Both caps are applied in :func:`compact_history`, which is the only function
the runners need to know about.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger

from ..llm.base import LLMClient
from ..orm.models.conversation import ThreadMessage
from .thread_store import PROD_THREAD_STORE, ThreadStore
from ..orm.models.workspace import Skill, WorkspaceSkill

logger = get_logger("AGENT/MEMORY")


# Marker on the synthetic summary row's ``tool_name`` column. Picked because
# it's a string slot that already exists, is otherwise unused for system rows,
# and is easy to grep for.
SUMMARY_TOOL_NAME = "memory_summary"
_SUMMARY_TURN_ORD = 1  # one slot after the static workspace prompt at 0


@dataclass
class CompactionResult:
    """Tells the caller what compact_history did."""

    # Replacement `messages` list to hand to client.complete(). May be the
    # same list when no compaction was needed.
    messages: list[dict[str, Any]]
    # Number of source rows folded into the summary (0 when summary not run).
    summarised: int
    # Number of source rows dropped without summarisation (hard-cap overflow
    # without the memory skill).
    dropped: int


async def compact_history(
    db: AsyncSession,
    *,
    thread_id: uuid.UUID,
    workspace_id: uuid.UUID,
    rows: list[ThreadMessage],
    messages: list[dict[str, Any]],
    workspace_config: dict[str, Any],
    chat_client: LLMClient | None,
    thread_store: "ThreadStore | None" = None,
) -> CompactionResult:
    """Apply the hard cap (and, when configured, the soft cap) to ``rows`` and
    return a possibly-shortened replacement ``messages`` list.

    ``rows`` and ``messages`` are expected to be parallel (same order, same
    length) — ``messages[i]`` corresponds to ``rows[i]``. ``rows`` is what
    the runner already fetched via ``list_thread_messages``; we don't refetch.
    """

    hard_cap = _read_message_cap(workspace_config.get("agent_max_history_messages"))
    skill_cfg = await _load_memory_skill_config(db, workspace_id)
    soft_cap = _read_message_cap((skill_cfg or {}).get("message_threshold"))

    # Split: protected (system + summary marker) vs. trimmable (everything else).
    protected_indices: list[int] = []
    trimmable_indices: list[int] = []
    for i, row in enumerate(rows):
        if _is_protected(row):
            protected_indices.append(i)
        else:
            trimmable_indices.append(i)

    # Effective cap: whichever of the two is tighter. When the skill is
    # present its cap also gates whether summarisation runs (see below).
    effective_cap: int | None = None
    if hard_cap and soft_cap:
        effective_cap = min(hard_cap, soft_cap)
    elif hard_cap:
        effective_cap = hard_cap
    elif soft_cap:
        effective_cap = soft_cap

    drop_count = 0
    if effective_cap and len(trimmable_indices) > effective_cap:
        drop_count = len(trimmable_indices) - effective_cap

    if drop_count <= 0:
        return CompactionResult(messages=messages, summarised=0, dropped=0)

    dropped_indices = trimmable_indices[:drop_count]
    dropped_rows = [rows[i] for i in dropped_indices]
    kept_message_indices = sorted(
        protected_indices + trimmable_indices[drop_count:]
    )
    new_messages = [messages[i] for i in kept_message_indices]

    # If the memory skill is active and we have a chat client, summarise the
    # dropped rows on top of any existing summary, and persist.
    if skill_cfg is not None and chat_client is not None:
        existing_summary_idx = _find_summary_index(rows)
        existing_summary = rows[existing_summary_idx] if existing_summary_idx is not None else None
        new_summary_text = await _summarise(
            chat_client,
            previous=existing_summary.content if existing_summary else None,
            dropped=dropped_rows,
        )
        if new_summary_text:
            await _upsert_summary_row(
                db,
                thread_id=thread_id,
                existing=existing_summary,
                text=new_summary_text,
                thread_store=thread_store,
            )
            framed = _summary_message(new_summary_text)
            if existing_summary_idx is not None:
                # The summary row was already kept (it's protected). Rewrite
                # its entry in the outgoing messages list so the LLM sees the
                # fresh text this turn.
                new_messages = [
                    framed if rows[idx] is existing_summary else messages[idx]
                    for idx in kept_message_indices
                ]
            else:
                # No prior summary on the thread — splice a fresh one in
                # right after the static system row (or at the head if there
                # isn't one).
                new_messages = _insert_summary(new_messages, framed)
            logger.log(
                f"memory: summarised {len(dropped_rows)} rows for thread {thread_id} "
                f"(soft_cap={soft_cap}, hard_cap={hard_cap})"
            )
            return CompactionResult(
                messages=new_messages,
                summarised=len(dropped_rows),
                dropped=0,
            )

    logger.log(
        f"memory: dropped {len(dropped_rows)} rows for thread {thread_id} "
        f"(hard_cap={hard_cap}); memory skill not active"
    )
    return CompactionResult(
        messages=new_messages,
        summarised=0,
        dropped=len(dropped_rows),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _read_message_cap(raw: Any) -> int | None:
    """Coerce a config value into a positive int message cap, or ``None``."""

    if raw is None:
        return None
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


async def _load_memory_skill_config(
    db: AsyncSession, workspace_id: uuid.UUID,
) -> dict[str, Any] | None:
    """Return the ``Skill.config`` of the workspace's ``identifier='memory'``
    skill, or ``None`` when the workspace doesn't have one wired up."""

    row = (await db.execute(
        select(Skill)
        .join(WorkspaceSkill, WorkspaceSkill.skill_id == Skill.id)
        .where(
            WorkspaceSkill.workspace_id == workspace_id,
            Skill.identifier == "memory",
        )
        .limit(1)
    )).scalar_one_or_none()
    if row is None:
        return None
    return row.config or {}


def _is_protected(row: ThreadMessage) -> bool:
    """Static workspace system prompt + the rolling summary row are never
    trimmed."""

    if row.role != "system":
        return False
    # The static workspace prompt sits at turn_ord=0 and has no tool_name.
    if (row.tool_name or "") == SUMMARY_TOOL_NAME:
        return True
    if row.turn_ord == 0:
        return True
    return False


def _find_summary_index(rows: list[ThreadMessage]) -> int | None:
    for i, r in enumerate(rows):
        if r.role == "system" and (r.tool_name or "") == SUMMARY_TOOL_NAME:
            return i
    return None


async def _summarise(
    client: LLMClient,
    *,
    previous: str | None,
    dropped: list[ThreadMessage],
) -> str:
    """Ask the LLM to fold ``dropped`` rows into ``previous`` (if any)."""

    transcript_lines: list[str] = []
    for r in dropped:
        role = r.role
        content = (r.content or "").strip()
        if not content and not r.tool_calls:
            continue
        if role == "tool":
            transcript_lines.append(f"[tool:{r.tool_name or '?'}] {content}")
        elif role == "assistant":
            if r.tool_calls:
                names = ", ".join(tc.get("name", "?") for tc in (r.tool_calls or []))
                transcript_lines.append(
                    f"[assistant tool_calls={names}] {content}".rstrip()
                )
            else:
                transcript_lines.append(f"[assistant] {content}")
        elif role == "user":
            transcript_lines.append(f"[user] {content}")
        # system rows that reach here are unusual (would've been protected);
        # skip rather than recurse them into the summary.

    transcript = "\n".join(transcript_lines).strip()
    if not transcript:
        return previous or ""

    system = (
        "You are a memory compactor for an AI assistant. You will receive (a) "
        "a running summary of an earlier conversation and (b) a transcript of "
        "additional messages that need to be folded into the summary. Produce "
        "an updated, dense summary that preserves task-relevant facts, user "
        "preferences, decisions, named entities and pending follow-ups. Drop "
        "small-talk. Keep it under 400 words. Reply with the summary text "
        "only — no preamble, no headings."
    )
    prior = (previous or "").strip() or "(no prior summary)"
    user = (
        f"Running summary so far:\n{prior}\n\n"
        f"New messages to fold in:\n{transcript}"
    )

    try:
        resp = await client.complete(
            [{"role": "user", "content": user}], system=system,
        )
    except Exception as exc:
        logger.log(f"memory summarisation failed: {exc!r}; keeping previous summary")
        return previous or ""

    text = (resp.content or "").strip()
    return text or (previous or "")


async def _upsert_summary_row(
    db: AsyncSession,
    *,
    thread_id: uuid.UUID,
    existing: ThreadMessage | None,
    text: str,
    thread_store: "ThreadStore | None" = None,
) -> None:
    if existing is not None:
        existing.content = text
        await db.flush()
        return
    store = thread_store or PROD_THREAD_STORE
    row = store.new_message(
        thread_id=thread_id,
        role="system",
        content=text,
        tool_name=SUMMARY_TOOL_NAME,
        turn_ord=_SUMMARY_TURN_ORD,
    )
    db.add(row)
    await db.flush()


def _summary_message(text: str) -> dict[str, Any]:
    return {
        "role": "system",
        "content": (
            "The following is a summary of earlier conversation that has been "
            "compacted to keep within the context budget. Treat it as ground "
            "truth and continue the conversation accordingly.\n\n"
            f"{text}"
        ),
    }


def _insert_summary(
    messages: list[dict[str, Any]], summary: dict[str, Any],
) -> list[dict[str, Any]]:
    """Place the summary right after the leading system row (if any). The
    runner re-fetches history every turn so we don't worry about duplicates
    across turns — only within this single call."""

    out: list[dict[str, Any]] = []
    inserted = False
    for m in messages:
        out.append(m)
        if not inserted and m.get("role") == "system":
            out.append(summary)
            inserted = True
    if not inserted:
        out.insert(0, summary)
    return out
