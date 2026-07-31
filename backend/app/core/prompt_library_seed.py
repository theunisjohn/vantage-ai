"""Idempotently seed app.prompt_store from config/prompt_library.json.

The former standalone "prompt library" table was merged into ``prompt_store``;
its seed catalogue of browseable templates now lands directly as typeless
prompt-store rows (domain / title / prompt_text), linkable to workspaces.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from ..orm.models.llm import PromptStore
from .logger import get_logger

logger = get_logger("CORE/PROMPT_SEED")


def _seed_path() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "prompt_library.json"


async def seed_prompt_library(engine: AsyncEngine) -> None:
    """Insert any missing (domain, title) rows from the seed JSON. Never updates
    rows that already exist — admins can edit through the API and their edits
    are preserved across restarts.
    """
    path = _seed_path()
    if not path.exists():
        logger.log(f"prompt seed file not found at {path} — skipping")
        return

    payload = json.loads(path.read_text(encoding="utf-8"))
    entries = payload.get("entries") or []
    if not entries:
        return

    async with AsyncSession(engine) as session:
        existing = (
            await session.execute(select(PromptStore.domain, PromptStore.title))
        ).all()
        seen = {(row[0], row[1]) for row in existing}

        added = 0
        for entry in entries:
            domain = entry.get("domain")
            title = entry.get("title")
            prompt_text = entry.get("prompt_text")
            if not (domain and title and prompt_text):
                continue
            if (domain, title) in seen:
                continue
            session.add(
                PromptStore(domain=domain, title=title, prompt_text=prompt_text)
            )
            added += 1

        if added:
            await session.commit()
            logger.log(f"prompt_store: inserted {added} seed prompts")
        else:
            logger.log("prompt_store: no new seed prompts to insert")
