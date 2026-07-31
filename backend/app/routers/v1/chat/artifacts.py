"""Consumer-dashboard "My Artifacts" persistence.

Every file the toy box produces (humanizer/summarizer briefs, visualizer
dashboard specs, formatter exports) and every text extraction from a chat
attachment lands here: the payload goes to MinIO, a ``runtime.chat_artifact``
row carries the metadata the dashboards' artifact grid renders.

Saving is best-effort from the producing paths — a down object store logs a
warning and never fails the chat turn or tool run that created the file.
"""

import re
import unicodedata
import uuid
from pathlib import PurePosixPath

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from ....core import object_store
from ....core.object_store import ObjectStoreError
from ....orm.models.conversation import ChatArtifact

from app.core.logger import get_logger
logger = get_logger("CHAT/ARTIFACTS")

# The grid shows the newest first; cap the response so a heavy user's list
# stays a single cheap query.
MAX_LISTED_ARTIFACTS = 200


def _safe_filename(name: str) -> str:
    """Reduce an arbitrary upload name to something object-key and
    content-disposition safe."""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")
    return name[:120] or "artifact"


async def save_artifact(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID | None,
    source: str,
    filename: str,
    mime: str,
    payload: bytes,
) -> ChatArtifact:
    filename = _safe_filename(filename)
    artifact_id = uuid.uuid4()
    object_key = f"{user_id}/{artifact_id}/{filename}"
    await object_store.put_object(object_key, payload, mime)

    artifact = ChatArtifact(
        id=artifact_id,
        user_id=user_id,
        workspace_id=workspace_id,
        thread_id=thread_id,
        source=source,
        filename=filename,
        mime=mime,
        size_bytes=len(payload),
        object_key=object_key,
    )
    db.add(artifact)
    await db.commit()
    return artifact


async def save_artifact_quietly(db: AsyncSession, **kwargs) -> None:
    """Best-effort :func:`save_artifact` for the chat/toybox hot paths."""
    try:
        await save_artifact(db, **kwargs)
    except ObjectStoreError as exc:
        logger.log(f"artifact not saved (object store unavailable): {exc}")
        await db.rollback()
    except Exception as exc:  # noqa: BLE001 — never fail the producing request
        logger.log(f"artifact not saved: {exc}")
        await db.rollback()


async def list_artifacts(
    db: AsyncSession, *, user_id: uuid.UUID,
) -> list[ChatArtifact]:
    result = await db.execute(
        select(ChatArtifact)
        .where(ChatArtifact.user_id == user_id)
        .order_by(desc(ChatArtifact.created_at))
        .limit(MAX_LISTED_ARTIFACTS)
    )
    return list(result.scalars().all())


async def load_artifact_payload(
    db: AsyncSession, artifact_id: uuid.UUID, *, user_id: uuid.UUID,
) -> tuple[bytes, str, str]:
    """Fetch one of the caller's artifacts for download.

    Returns ``(payload, mime, filename)``. Other users' artifacts 404 rather
    than 403 so ids can't be probed."""
    result = await db.execute(
        select(ChatArtifact).where(
            ChatArtifact.id == artifact_id, ChatArtifact.user_id == user_id,
        )
    )
    artifact = result.scalar_one_or_none()
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    try:
        payload = await object_store.get_object(artifact.object_key)
    except ObjectStoreError as exc:
        logger.log(f"artifact download failed: {exc}")
        raise HTTPException(
            status_code=502,
            detail="The artifact store is unavailable right now.",
        ) from exc
    return payload, artifact.mime, artifact.filename


async def delete_artifact(
    db: AsyncSession, artifact_id: uuid.UUID, *, user_id: uuid.UUID,
) -> None:
    """Delete one of the caller's artifacts: object first, then the row.

    A missing/unreachable object is logged but doesn't block the delete —
    the row is what the grid renders, and an orphaned object is harmless."""
    result = await db.execute(
        select(ChatArtifact).where(
            ChatArtifact.id == artifact_id, ChatArtifact.user_id == user_id,
        )
    )
    artifact = result.scalar_one_or_none()
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found.")
    try:
        await object_store.delete_object(artifact.object_key)
    except ObjectStoreError as exc:
        logger.log(f"artifact object not deleted: {exc}")
    await db.delete(artifact)
    await db.commit()


def artifact_filename(name: str | None, *, fallback: str, ext: str) -> str:
    """Filename for a new artifact: the user-provided name when given
    (extension normalised so 'brief.md' doesn't become 'brief.md.md'),
    otherwise the generated fallback stem."""
    stem = (name or "").strip()
    if not stem:
        stem = fallback
    elif stem.lower().endswith(f".{ext}"):
        stem = stem[: -(len(ext) + 1)]
    return f"{_safe_filename(stem)}.{ext}"


def extraction_filename(attachment_name: str) -> str:
    """Name for the stored extraction of an uploaded file: keep the stem so
    the tile is recognisable, mark it as extracted text."""
    stem = PurePosixPath(attachment_name).stem or attachment_name
    return f"{_safe_filename(stem)}.txt"
