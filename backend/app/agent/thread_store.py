"""Thread-store indirection so the agent loop can persist to either the
production chat tables (``runtime.thread`` / ``runtime.thread_message``) or the
experiment tables (``runtime.experiment_thread`` /
``runtime.experiment_thread_message``).

The runner and workflow build message rows and read history through a
``ThreadStore`` instead of importing the models directly. The default store is
the production one and is behaviourally identical to the previous direct calls,
so the live chat path is unchanged; experiments pass the experiment store so
their scratch conversations never land in the playground's thread list.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..orm.models.conversation import Thread, ThreadMessage
from ..orm.models.experiment import ExperimentThread, ExperimentThreadMessage


@dataclass(frozen=True)
class ThreadStore:
    """Bundles the thread + message models for one persistence target. All
    history reads/writes in the agent loop go through these so the same loop
    serves production chat and experiment runs."""

    thread_model: type
    message_model: type

    # --- construction -----------------------------------------------------

    def new_message(self, **kwargs: Any):
        """Build (but don't add) a message row for this store's table."""
        return self.message_model(**kwargs)

    # --- reads ------------------------------------------------------------

    async def get_thread(self, db: AsyncSession, thread_id: uuid.UUID):
        return (await db.execute(
            select(self.thread_model).where(self.thread_model.id == thread_id)
        )).scalar_one_or_none()

    async def list_messages(self, db: AsyncSession, thread_id: uuid.UUID) -> list:
        M = self.message_model
        return list((await db.execute(
            select(M)
            .where(M.thread_id == thread_id)
            .order_by(M.turn_ord.asc(), M.created_at.asc())
        )).scalars().all())

    async def last_turn_ord(self, db: AsyncSession, thread_id: uuid.UUID) -> int:
        M = self.message_model
        last = (await db.execute(
            select(M.turn_ord)
            .where(M.thread_id == thread_id)
            .order_by(M.turn_ord.desc())
            .limit(1)
        )).scalar()
        return (last or 0) + 1

    async def get_system_message(self, db: AsyncSession, thread_id: uuid.UUID):
        M = self.message_model
        return (await db.execute(
            select(M)
            .where(M.thread_id == thread_id, M.role == "system")
            .order_by(M.turn_ord.asc())
            .limit(1)
        )).scalar_one_or_none()


# The two concrete stores. PROD is the default everywhere; EXPERIMENT is passed
# by the experiment orchestrator.
PROD_THREAD_STORE = ThreadStore(thread_model=Thread, message_model=ThreadMessage)
EXPERIMENT_THREAD_STORE = ThreadStore(
    thread_model=ExperimentThread, message_model=ExperimentThreadMessage,
)
