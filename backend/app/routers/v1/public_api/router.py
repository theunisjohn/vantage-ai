"""Public, API-key-authenticated chat surface for published agents.

Mounted under the literal ``/api`` prefix with the agent slug as a path
parameter — ``/api/<slug>/...`` — so it never collides with the internal
literal routers (/auth, /chat, …). Every route authenticates with the
``X-API-Key`` header (``get_api_user``) and re-uses the exact chat services
the UI uses, so API chat == UI chat.
"""

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ....agent import status_bus
from ....core.auth import get_api_user
from ....core.database import AsyncSessionLocal, get_app_db
from ....orm.pydantic.agent import (
    AgentChatRequest,
    AgentChatResponse,
    ThreadMessageResponse,
    ToolInvocationTrace,
)
from ....orm.pydantic.conversation import CreateThreadRequest, ThreadResponse
from ..chat.service import (
    create_thread,
    get_thread,
    list_thread_messages,
    run_thread_chat,
)
from .service import assert_thread_in_workspace, resolve_published_api_workspace

router = APIRouter(prefix="/api", tags=["public-api"])


@router.post("/{slug}/threads", response_model=ThreadResponse, status_code=201)
async def create_thread_endpoint(
    slug: str,
    body: CreateThreadRequest,
    current_user: dict = Depends(get_api_user),
    db: AsyncSession = Depends(get_app_db),
):
    ws = await resolve_published_api_workspace(db, slug)
    return await create_thread(
        db,
        label=body.label,
        workspace_id=ws.id,
        user_id=uuid.UUID(current_user["sub"]),
        last_used_llm_provider_id=body.last_used_llm_provider_id,
    )


@router.get("/{slug}/threads/{thread_id}", response_model=ThreadResponse)
async def get_thread_endpoint(
    slug: str,
    thread_id: uuid.UUID,
    current_user: dict = Depends(get_api_user),
    db: AsyncSession = Depends(get_app_db),
):
    ws = await resolve_published_api_workspace(db, slug)
    await assert_thread_in_workspace(db, thread_id, ws.id)
    return await get_thread(db, thread_id)


@router.get(
    "/{slug}/threads/{thread_id}/messages",
    response_model=list[ThreadMessageResponse],
)
async def list_thread_messages_endpoint(
    slug: str,
    thread_id: uuid.UUID,
    current_user: dict = Depends(get_api_user),
    db: AsyncSession = Depends(get_app_db),
):
    ws = await resolve_published_api_workspace(db, slug)
    await assert_thread_in_workspace(db, thread_id, ws.id)
    return await list_thread_messages(db, thread_id)


@router.post(
    "/{slug}/threads/{thread_id}/chats",
    response_model=AgentChatResponse,
    status_code=201,
)
async def create_chat_endpoint(
    slug: str,
    thread_id: uuid.UUID,
    body: AgentChatRequest,
    current_user: dict = Depends(get_api_user),
    db: AsyncSession = Depends(get_app_db),
):
    ws = await resolve_published_api_workspace(db, slug)
    await assert_thread_in_workspace(db, thread_id, ws.id)
    result = await run_thread_chat(
        db,
        thread_id,
        query=body.query,
        llm_provider_id=body.llm_provider_id,
        current_user=current_user,
    )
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


@router.post("/{slug}/threads/{thread_id}/chats/stream", status_code=200)
async def create_chat_stream_endpoint(
    slug: str,
    thread_id: uuid.UUID,
    body: AgentChatRequest,
    current_user: dict = Depends(get_api_user),
    db: AsyncSession = Depends(get_app_db),
):
    """SSE streaming variant — same event protocol as the UI chat stream
    (``status`` / ``tool_call`` / ``token`` / ``done``)."""
    # Gate before opening the stream so failures surface as a normal HTTP error.
    ws = await resolve_published_api_workspace(db, slug)
    await assert_thread_in_workspace(db, thread_id, ws.id)

    async def _generate():
        def _sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        q = status_bus.open_channel(thread_id)
        task: asyncio.Task | None = None
        result_holder: list = []
        error_holder: list = []

        async def _run():
            try:
                async with AsyncSessionLocal() as run_db:
                    r = await run_thread_chat(
                        run_db,
                        thread_id,
                        query=body.query,
                        llm_provider_id=body.llm_provider_id,
                        current_user=current_user,
                    )
                    result_holder.append(r)
            except Exception as exc:  # noqa: BLE001
                error_holder.append(str(exc))
            finally:
                status_bus.close_channel(thread_id)

        task = asyncio.create_task(_run())

        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=120.0)
            except asyncio.TimeoutError:
                yield _sse("error", {"detail": "Agent timed out."})
                break
            if event.get("type") == "done":
                break
            if event.get("type") == "status":
                yield _sse("status", {"text": event.get("text", "")})
            elif event.get("type") == "tool_call":
                yield _sse("tool_call", {
                    "name": event.get("name", ""),
                    "label": event.get("label", ""),
                })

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
        CHUNK = 4
        text = result.response or ""
        for i in range(0, max(1, len(text)), CHUNK):
            yield _sse("token", {"text": text[i : i + CHUNK]})
            await asyncio.sleep(0)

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
