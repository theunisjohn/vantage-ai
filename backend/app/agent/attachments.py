"""Chat attachment validation + conversion for multimodal turns.

Consumers can attach up to :data:`MAX_ATTACHMENTS` files (≤ :data:`MAX_FILE_BYTES`
each) to a chat turn. This module turns those uploads into two things the
agent pipeline understands:

* **A content suffix** — extracted text from PDFs and structured-text files,
  wrapped in ``[[attachment:<name>]] … [[/attachment]]`` markers and appended
  to the persisted user message. Because it lives in ``ThreadMessage.content``,
  the document text stays in the LLM's view on follow-up turns with no schema
  change; the consumer UI folds the markers back into a filename chip.

* **Image parts** — normalised ``{"type": "image", "mime", "data"}`` blocks
  handed to the provider adapters for the *current* turn only (pixels can't be
  replayed through the text history). A ``[[attachment-image:<name>]]`` marker
  is still persisted so both the UI and later turns know an image was shared.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from fastapi import HTTPException

from app.core.logger import get_logger

from ..orm.pydantic.agent import ChatAttachment

logger = get_logger("AGENT/ATTACHMENTS")

MAX_ATTACHMENTS = 5
MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB per file (decoded)

# Cap on extracted text per file so one big CSV can't blow the context window.
MAX_TEXT_CHARS_PER_FILE = 40_000

IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
PDF_MIMES = {"application/pdf"}
TEXT_MIMES = {
    "text/plain",
    "text/markdown",
    "text/csv",
    "text/tab-separated-values",
    "application/json",
    "application/xml",
    "text/xml",
    "application/x-yaml",
    "application/yaml",
    "text/yaml",
    "text/x-yaml",
}

# Browsers leave ``type`` empty (or send octet-stream) for less common text
# extensions; fall back to the filename so .md/.yaml uploads still work.
_EXT_TO_MIME = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".json": "application/json",
    ".xml": "application/xml",
    ".yaml": "application/x-yaml",
    ".yml": "application/x-yaml",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


@dataclass
class ProcessedAttachments:
    """What the chat pipeline needs from a validated upload batch."""

    # Marker-wrapped extracted text, appended to the persisted user message.
    content_suffix: str = ""
    # Normalised image blocks for the current turn's LLM call.
    image_parts: list[dict[str, Any]] = field(default_factory=list)
    # ``(filename, full extracted text)`` per document upload, unclipped —
    # the chat service persists these to the "My Artifacts" object store.
    extracted_texts: list[tuple[str, str]] = field(default_factory=list)


def _resolve_mime(att: ChatAttachment) -> str:
    mime = (att.mime or "").split(";")[0].strip().lower()
    if mime and mime != "application/octet-stream":
        return mime
    ext = PurePosixPath(att.name.lower()).suffix
    return _EXT_TO_MIME.get(ext, mime)


def _decode(att: ChatAttachment) -> bytes:
    try:
        return base64.b64decode(att.data_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Attachment '{att.name}' is not valid base64 data.",
        ) from exc


def _extract_pdf_text(data: bytes, name: str) -> str:
    import pymupdf  # a.k.a. fitz — already a backend dependency (rag extractors)

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=400,
            detail=f"Attachment '{name}' could not be read as a PDF.",
        ) from exc
    try:
        pages = [page.get_text("text").strip() for page in doc]
    finally:
        doc.close()
    return "\n\n".join(p for p in pages if p)


def _decode_text(data: bytes, name: str, mime: str) -> str:
    text = data.decode("utf-8", errors="replace")
    if mime == "application/json":
        # Pretty-print compact JSON so the model gets readable structure;
        # leave it untouched when it doesn't parse (e.g. JSON Lines).
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
        except ValueError:
            pass
    return text


def _clip(text: str, name: str) -> str:
    if len(text) <= MAX_TEXT_CHARS_PER_FILE:
        return text
    return (
        text[:MAX_TEXT_CHARS_PER_FILE]
        + f"\n… [truncated: '{name}' exceeds the {MAX_TEXT_CHARS_PER_FILE:,}-character limit]"
    )


def process_attachments(
    attachments: list[ChatAttachment] | None,
) -> ProcessedAttachments:
    """Validate and convert a chat turn's uploads.

    Raises ``HTTPException`` (400/413) on limit or format violations so the
    router surfaces a clear error before any LLM spend.
    """
    if not attachments:
        return ProcessedAttachments()

    if len(attachments) > MAX_ATTACHMENTS:
        raise HTTPException(
            status_code=400,
            detail=f"Too many attachments: max {MAX_ATTACHMENTS} files per message.",
        )

    suffix_parts: list[str] = []
    image_parts: list[dict[str, Any]] = []
    extracted_texts: list[tuple[str, str]] = []

    for att in attachments:
        mime = _resolve_mime(att)
        if mime not in IMAGE_MIMES | PDF_MIMES | TEXT_MIMES:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Attachment '{att.name}' has unsupported type '{mime or 'unknown'}'. "
                    "Allowed: images (png, jpeg, webp, gif), PDF, and text files "
                    "(txt, md, csv, tsv, json, xml, yaml)."
                ),
            )

        data = _decode(att)
        if len(data) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Attachment '{att.name}' is {len(data) / (1024 * 1024):.1f} MB; "
                    f"the limit is {MAX_FILE_BYTES // (1024 * 1024)} MB per file."
                ),
            )

        if mime in IMAGE_MIMES:
            image_parts.append({"type": "image", "mime": mime, "data": att.data_b64})
            suffix_parts.append(f"[[attachment-image:{att.name}]]")
            continue

        if mime in PDF_MIMES:
            text = _extract_pdf_text(data, att.name)
        else:
            text = _decode_text(data, att.name, mime)

        text = text.strip()
        if text:
            extracted_texts.append((att.name, text))
        text = _clip(text, att.name)
        if not text:
            text = "(no extractable text)"
        suffix_parts.append(f"[[attachment:{att.name}]]\n{text}\n[[/attachment]]")

    logger.log(
        f"processed {len(attachments)} attachment(s): "
        f"{len(image_parts)} image(s), {len(suffix_parts) - len(image_parts)} document(s)"
    )
    return ProcessedAttachments(
        content_suffix="\n\n" + "\n\n".join(suffix_parts) if suffix_parts else "",
        image_parts=image_parts,
        extracted_texts=extracted_texts,
    )


def attach_images_to_last_user_message(
    messages: list[dict[str, Any]],
    image_parts: list[dict[str, Any]],
) -> None:
    """Convert the most recent user message into multimodal parts, in place.

    Called *after* history compaction so summarisation only ever sees plain
    strings; provider adapters translate the parts into their wire formats.
    """
    if not image_parts:
        return
    for m in reversed(messages):
        if m.get("role") == "user":
            text = m.get("content") or ""
            m["content"] = [{"type": "text", "text": text}, *image_parts]
            return
