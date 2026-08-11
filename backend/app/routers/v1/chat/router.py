import asyncio
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ....agent import status_bus
from ....core.auth import require_minimum_role
from ....core.database import AsyncSessionLocal, get_app_db
from ....orm.pydantic.agent import (
    AgentChatRequest,
    AgentChatResponse,
    ThreadMessageResponse,
    ThreadStatsResponse,
    ToolInvocationTrace,
    UpdateThreadStatsRatingRequest,
    WorkspaceStatsSummary,
)
from ....orm.pydantic.conversation import (
    CreateThreadRequest,
    ThreadResponse,
    UpdateThreadRequest,
)
from ....orm.pydantic.artifact import ArtifactResponse
from ....orm.pydantic.toybox import (
    ToyboxExportRequest,
    ToyboxTransformRequest,
    ToyboxTransformResponse,
)
from .artifacts import (
    artifact_filename,
    delete_artifact,
    list_artifacts,
    load_artifact_payload,
    save_artifact_quietly,
)
from .toybox import build_export, render_dashboard_pdf, run_transform
from .service import (
    assert_workspace_accessible,
    clear_thread_messages,
    create_thread,
    delete_thread,
    fork_thread,
    get_stats_for_message,
    get_thread,
    list_ratings_for_thread,
    list_thread_messages,
    list_threads,
    list_threads_for_user,
    run_thread_chat,
    summarize_workspace_stats_for_user,
    update_message_rating,
    update_thread,
)

from app.core.logger import get_logger
logger = get_logger("CHAT/ROUTER")

router = APIRouter(prefix="/chat", tags=["chat"])


# ---------------------------------------------------------------------------
# Threads — scoped to a workspace
# ---------------------------------------------------------------------------

@router.post(
    "/workspaces/{workspace_id}/threads",
    response_model=ThreadResponse,
    status_code=201,
)
async def create_thread_endpoint(
    workspace_id: uuid.UUID,
    body: CreateThreadRequest,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    await assert_workspace_accessible(db, workspace_id, current_user)
    return await create_thread(
        db,
        label=body.label,
        workspace_id=workspace_id,
        user_id=uuid.UUID(current_user["sub"]),
        last_used_llm_provider_id=body.last_used_llm_provider_id,
    )


@router.get(
    "/workspaces/{workspace_id}/threads",
    response_model=list[ThreadResponse],
)
async def list_threads_endpoint(
    workspace_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    await assert_workspace_accessible(db, workspace_id, current_user)
    return await list_threads(db, workspace_id)


@router.get(
    "/workspaces/{workspace_id}/threads/mine",
    response_model=list[ThreadResponse],
)
async def list_my_threads_endpoint(
    workspace_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """Threads in this workspace created by the calling user. Used by the
    consumer dashboard so each user only sees their own session list."""
    await assert_workspace_accessible(db, workspace_id, current_user)
    return await list_threads_for_user(
        db,
        workspace_id,
        user_id=uuid.UUID(current_user["sub"]),
    )


@router.get(
    "/stats/by-workspace",
    response_model=list[WorkspaceStatsSummary],
)
async def workspace_stats_summary_endpoint(
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """Per-agent (workspace) averaged turn stats across the calling user's own
    threads — avg tokens in/out, avg latency, avg rating. Backs the playground
    lane's per-agent overview. Only workspaces with recorded turns appear."""
    return await summarize_workspace_stats_for_user(
        db, user_id=uuid.UUID(current_user["sub"]),
    )


@router.get("/threads/{thread_id}", response_model=ThreadResponse)
async def get_thread_endpoint(
    thread_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_thread(db, thread_id)


@router.patch("/threads/{thread_id}", response_model=ThreadResponse)
async def update_thread_endpoint(
    thread_id: uuid.UUID,
    body: UpdateThreadRequest,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_thread(
        db,
        thread_id,
        label=body.label,
        last_used_llm_provider_id=body.last_used_llm_provider_id,
    )


@router.post(
    "/threads/{thread_id}/fork",
    response_model=ThreadResponse,
    status_code=201,
)
async def fork_thread_endpoint(
    thread_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """Fork a chat: a new thread pre-seeded with a copy of the source's last
    (at most 20) visible turns. Used by the playground and consumer chats."""
    return await fork_thread(db, thread_id, current_user=current_user)


@router.delete("/threads/{thread_id}", status_code=204)
async def delete_thread_endpoint(
    thread_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_thread(db, thread_id)


# ---------------------------------------------------------------------------
# Agentic chat — runs the agent loop for a user turn
# ---------------------------------------------------------------------------

@router.post(
    "/threads/{thread_id}/chats",
    response_model=AgentChatResponse,
    status_code=201,
)
async def create_chat_endpoint(
    thread_id: uuid.UUID,
    body: AgentChatRequest,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    logger.log(f"Creating chat in thread {thread_id} with query '{body.query}' using LLM provider {body.llm_provider_id}")
    logger.log(f"Current user: {current_user}")
    logger.log("execute run_thread_chat")
    result = await run_thread_chat(
        db,
        thread_id,
        query=body.query,
        llm_provider_id=body.llm_provider_id,
        current_user=current_user,
        attachments=body.attachments,
    )
    logger.log("execute AgentChatResponse")
    return AgentChatResponse(
        message_id=result.final_message_id,
        response=result.response,
        iterations=result.iterations,
        tool_trace=[
            ToolInvocationTrace(
                tool_call_id=t.tool_call_id,
                name=t.name,
                arguments=t.arguments,
                result=t.result,
                error=t.error,
            )
            for t in result.tool_trace
        ],
        path=result.path,
    )


@router.post(
    "/threads/{thread_id}/chats/stream",
    status_code=200,
)
async def create_chat_stream_endpoint(
    thread_id: uuid.UUID,
    body: AgentChatRequest,
    current_user: dict = Depends(require_minimum_role(4)),
):
    """Server-sent events streaming endpoint.

    Emits a sequence of SSE events while the agent runs:
      - ``status`` events (Retrieving…, tool calls, Synthesizing…)
      - ``token`` events carrying the final answer character-by-character
      - a final ``done`` event with the message_id, iterations, path, and tool_trace

    The non-streaming POST .../chats endpoint is unchanged — this is opt-in.
    """
    async def _generate():
        def _sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        # Open the status channel before starting the runner so no events
        # are missed. The runner emits non-blocking into this queue.
        q = status_bus.open_channel(thread_id)

        # Run the agent in a background task so we can drain the queue
        # concurrently and forward events to the client.
        task: asyncio.Task | None = None
        result_holder: list = []
        error_holder: list = []

        async def _run():
            try:
                async with AsyncSessionLocal() as db:
                    r = await run_thread_chat(
                        db,
                        thread_id,
                        query=body.query,
                        llm_provider_id=body.llm_provider_id,
                        current_user=current_user,
                        attachments=body.attachments,
                    )
                    result_holder.append(r)
            except HTTPException as exc:
                # The runner translates provider faults into 502s; forward the
                # detail alone so the client isn't shown a "502: " prefix.
                error_holder.append(str(exc.detail))
            except Exception as exc:  # noqa: BLE001
                error_holder.append(str(exc))
            finally:
                status_bus.close_channel(thread_id)

        task = asyncio.create_task(_run())

        # Drain status events and forward to client until the runner is done.
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=120.0)
            except asyncio.TimeoutError:
                # The runner task is still alive and may yet commit its answer,
                # so end the stream here rather than falling through to the
                # result handling below (which would emit a second terminal
                # event on the same connection).
                yield _sse("error", {"detail": "Agent timed out."})
                return

            if event.get("type") == "done":
                break

            if event.get("type") == "status":
                yield _sse("status", {"text": event.get("text", "")})

            elif event.get("type") == "tool_call":
                yield _sse("tool_call", {
                    "name": event.get("name", ""),
                    "label": event.get("label", ""),
                })

        # Ensure runner task completed.
        if task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=10.0)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                pass

        if error_holder:
            yield _sse("error", {"detail": error_holder[0]})
            return

        if not result_holder:
            yield _sse("error", {"detail": "No result from agent."})
            return

        result = result_holder[0]

        # Stream the answer text in small chunks so it appears to type out.
        # Chunk size ≈4 chars — large enough to avoid excessive events, small
        # enough to feel smooth.
        CHUNK = 4
        text = result.response or ""
        for i in range(0, max(1, len(text)), CHUNK):
            yield _sse("token", {"text": text[i : i + CHUNK]})
            await asyncio.sleep(0)  # yield control without artificial delay

        # Final done event — carries all metadata so the frontend can update
        # its state without a separate fetch.
        yield _sse("done", {
            "message_id": str(result.final_message_id),
            "iterations": result.iterations,
            "path": result.path,
            "tool_trace": [
                {
                    "tool_call_id": t.tool_call_id,
                    "name": t.name,
                    "label": t.name.split("__")[0].replace("_", " ").title(),
                    "error": t.error,
                }
                for t in result.tool_trace
            ],
        })

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/threads/{thread_id}/messages",
    response_model=list[ThreadMessageResponse],
)
async def list_thread_messages_endpoint(
    thread_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    return await list_thread_messages(db, thread_id)


@router.delete("/threads/{thread_id}/messages", status_code=204)
async def clear_thread_messages_endpoint(
    thread_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """Wipe every message in a thread; keep the thread + its stats."""
    await clear_thread_messages(db, thread_id)


# ---------------------------------------------------------------------------
# Toy box — consumer-dashboard transcript tools
# ---------------------------------------------------------------------------

@router.post(
    "/threads/{thread_id}/toybox/transform",
    response_model=ToyboxTransformResponse,
)
async def toybox_transform_endpoint(
    thread_id: uuid.UUID,
    body: ToyboxTransformRequest,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """Humanizer / visualizer / summarizer: a single-shot LLM transform over
    the trailing slice of the thread's visible transcript. Nothing is
    persisted to the thread."""
    thread = await get_thread(db, thread_id)
    workspace = await assert_workspace_accessible(db, thread.workspace_id, current_user)
    result = await run_transform(
        db,
        thread,
        workspace,
        tool=body.tool,
        turns=body.turns,
        llm_provider_id=body.llm_provider_id,
    )
    # Every tool run also lands in the "My Artifacts" grid as a file: the
    # markdown tools as .md, the visualizer's dashboard rendered to PDF.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    if result.kind == "dashboard" and result.spec is not None:
        payload = render_dashboard_pdf(result.spec)
        ext, mime = "pdf", "application/pdf"
    else:
        payload = (result.content or "").encode("utf-8")
        ext, mime = "md", "text/markdown; charset=utf-8"
    filename = artifact_filename(body.name, fallback=f"{body.tool}-{stamp}", ext=ext)
    await save_artifact_quietly(
        db,
        user_id=uuid.UUID(current_user["sub"]),
        workspace_id=thread.workspace_id,
        thread_id=thread.id,
        source=body.tool,
        filename=filename,
        mime=mime,
        payload=payload,
    )
    return result


@router.post("/threads/{thread_id}/toybox/export")
async def toybox_export_endpoint(
    thread_id: uuid.UUID,
    body: ToyboxExportRequest,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """Formatter: download the last N visible turns as MD, PDF, or PPTX."""
    thread = await get_thread(db, thread_id)
    workspace = await assert_workspace_accessible(db, thread.workspace_id, current_user)
    payload, mime, filename = await build_export(
        db, thread, workspace, format=body.format, turns=body.turns,
    )
    if body.name and body.name.strip():
        # Named runs override the generated stamp filename for both the
        # browser download and the stored artifact.
        filename = artifact_filename(body.name, fallback=filename, ext=body.format)
    await save_artifact_quietly(
        db,
        user_id=uuid.UUID(current_user["sub"]),
        workspace_id=thread.workspace_id,
        thread_id=thread.id,
        source="formatter",
        filename=filename,
        mime=mime,
        payload=payload,
    )
    return Response(
        content=payload,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Artifacts — the consumer dashboards' "My Artifacts" grid
# ---------------------------------------------------------------------------

@router.get("/artifacts", response_model=list[ArtifactResponse])
async def list_artifacts_endpoint(
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """The calling user's artifacts across all their workspaces, newest
    first: toy-box tool outputs and extracted attachment text."""
    return await list_artifacts(db, user_id=uuid.UUID(current_user["sub"]))


@router.delete("/artifacts/{artifact_id}", status_code=204)
async def delete_artifact_endpoint(
    artifact_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    await delete_artifact(db, artifact_id, user_id=uuid.UUID(current_user["sub"]))


@router.get("/artifacts/{artifact_id}/download")
async def download_artifact_endpoint(
    artifact_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    payload, mime, filename = await load_artifact_payload(
        db, artifact_id, user_id=uuid.UUID(current_user["sub"]),
    )
    return Response(
        content=payload,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Per-turn stats + user rating
# ---------------------------------------------------------------------------

@router.get(
    "/messages/{message_id}/stats",
    response_model=ThreadStatsResponse,
)
async def get_message_stats_endpoint(
    message_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    return await get_stats_for_message(db, message_id)


@router.patch(
    "/messages/{message_id}/rating",
    response_model=ThreadStatsResponse,
)
async def update_message_rating_endpoint(
    message_id: uuid.UUID,
    body: UpdateThreadStatsRatingRequest,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    return await update_message_rating(db, message_id, rating=body.user_rating)


@router.get(
    "/threads/{thread_id}/ratings",
    response_model=dict[uuid.UUID, int | None],
)
async def list_thread_ratings_endpoint(
    thread_id: uuid.UUID,
    current_user: dict = Depends(require_minimum_role(4)),
    db: AsyncSession = Depends(get_app_db),
):
    """Bulk rehydration: ``{ assistant_message_id: user_rating }`` for the
    whole thread, so the playground can apply ratings to historical replies
    when a thread is opened."""
    return await list_ratings_for_thread(db, thread_id)
