"""Per-thread status event bus for the streaming chat endpoint.

The agent runner emits named status events (retrieving, tool_call, synthesizing,
done) into an asyncio.Queue keyed by thread_id. The SSE streaming endpoint
reads from that queue and forwards events to the browser as server-sent events.

The bus is in-process and ephemeral — events are lost if the worker restarts,
which is fine because they're only needed for the duration of a single request.
The queue is automatically cleaned up after the turn completes.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

# Maps thread_id → Queue of status dicts.
# Only populated while a streaming turn is in flight; cleared on completion.
_queues: dict[uuid.UUID, asyncio.Queue] = {}


def open_channel(thread_id: uuid.UUID) -> asyncio.Queue:
    """Create (or reuse) a status queue for this thread. Called by the
    streaming endpoint before launching the runner."""
    q: asyncio.Queue = asyncio.Queue(maxsize=64)
    _queues[thread_id] = q
    return q


def emit(thread_id: uuid.UUID, event: dict[str, Any]) -> None:
    """Non-blocking emit from inside the runner. If no queue exists (e.g.
    non-streaming call) or the queue is full, the event is silently dropped."""
    q = _queues.get(thread_id)
    if q is not None:
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


def close_channel(thread_id: uuid.UUID) -> None:
    """Sentinel: push a 'done' event and remove the queue. Called after the
    runner returns so the SSE reader knows to stop."""
    q = _queues.pop(thread_id, None)
    if q is None:
        return
    # The sentinel must land: dropping it on a full queue leaves the SSE
    # reader blocking until its 120s timeout even though the turn is over.
    # A status event we discard here has already been superseded anyway.
    while True:
        try:
            q.put_nowait({"type": "done"})
            return
        except asyncio.QueueFull:
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:  # drained concurrently; retry the put
                pass
