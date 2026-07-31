"""File -> ``ExtractResult`` extractors.

Each extractor returns an :class:`ExtractResult` carrying ordered
``Segment`` records (one per PDF page, DOCX heading-delimited section,
XLSX sheet, or a single segment for flat formats) and a document-level
metadata dict pulled from the underlying parser's native properties.
Extraction failures raise :class:`ExtractorError` so the ingestion loop
can log and skip gracefully.
"""

from __future__ import annotations

import mimetypes
import re
from datetime import datetime
from pathlib import Path

from .metadata import ExtractResult, Segment


class ExtractorError(RuntimeError):
    pass


SUPPORTED_EXTS = {".txt", ".md", ".pdf", ".docx", ".xlsx", ".csv", ".html", ".htm"}


def guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime:
        return mime
    ext = path.suffix.lower()
    return {
        ".md": "text/markdown",
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".csv": "text/csv",
        ".html": "text/html",
        ".htm": "text/html",
        ".txt": "text/plain",
    }.get(ext, "application/octet-stream")


def extract(path: Path, mime: str | None = None) -> ExtractResult:
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            return _extract_pdf(path)
        if ext == ".docx":
            return _extract_docx(path)
        if ext == ".xlsx":
            return _extract_xlsx(path)
        if ext in {".html", ".htm"}:
            return _extract_html(path.read_text(encoding="utf-8", errors="replace"))
        if ext == ".md":
            return _extract_markdown(path.read_text(encoding="utf-8", errors="replace"))
        if ext == ".txt":
            return _extract_plain_text(path.read_text(encoding="utf-8", errors="replace"))
        if ext == ".csv":
            return ExtractResult(
                segments=[Segment(text=path.read_text(encoding="utf-8", errors="replace"))],
            )
    except Exception as exc:  # noqa: BLE001
        raise ExtractorError(f"Failed to extract {path}: {exc}") from exc
    raise ExtractorError(f"Unsupported file type: {path.suffix}")


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def _extract_pdf(path: Path) -> ExtractResult:
    import pymupdf  # a.k.a. fitz

    doc = pymupdf.open(str(path))
    try:
        sizes: list[float] = []
        for page in doc:
            for block in page.get_text("dict").get("blocks", []):
                if block.get("type", 0) != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        if (span.get("text") or "").strip():
                            sizes.append(float(span.get("size", 0.0)))
        body_size = sorted(sizes)[len(sizes) // 2] if sizes else 0.0
        heading_threshold = body_size * 1.15

        segments: list[Segment] = []
        current_title: str | None = None
        current_parts: list[str] = []
        current_page: int | None = None

        def flush() -> None:
            body = "\n".join(p for p in current_parts if p).strip()
            if body or current_title:
                segments.append(Segment(
                    text=body, page_number=current_page, section_title=current_title,
                ))

        for idx, page in enumerate(doc):
            page_num = idx + 1
            for block in page.get_text("dict").get("blocks", []):
                if block.get("type", 0) != 0:
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    line_text = " ".join((s.get("text") or "") for s in spans).strip()
                    if not line_text:
                        continue
                    max_size = max((float(s.get("size", 0.0)) for s in spans), default=0.0)
                    is_heading = (
                        body_size > 0
                        and max_size >= heading_threshold
                        and len(line_text) <= 120
                        and not line_text.endswith(".")
                    )
                    if is_heading:
                        flush()
                        current_title = line_text
                        current_parts = []
                        current_page = page_num
                    else:
                        if current_page is None:
                            current_page = page_num
                        current_parts.append(line_text)
        flush()

        if not segments:
            segments = [Segment(text="")]

        raw = doc.metadata or {}
        doc_meta = _drop_nulls({
            "title": raw.get("title"),
            "author": raw.get("author"),
            "subject": raw.get("subject"),
            "keywords": raw.get("keywords"),
            "creator": raw.get("creator"),
            "producer": raw.get("producer"),
            "creation_date": raw.get("creationDate"),
            "mod_date": raw.get("modDate"),
            "page_count": doc.page_count,
            "encrypted": bool(doc.is_encrypted),
        })
        return ExtractResult(segments=segments, metadata=doc_meta)
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# DOCX
# ---------------------------------------------------------------------------

def _extract_docx(path: Path) -> ExtractResult:
    from docx import Document as DocxDocument

    doc = DocxDocument(str(path))

    segments: list[Segment] = []
    current_title: str | None = None
    current_parts: list[str] = []

    def flush() -> None:
        body = "\n".join(p for p in current_parts if p)
        if body.strip():
            segments.append(Segment(text=body, section_title=current_title))

    for para in doc.paragraphs:
        style_name = (getattr(para.style, "name", "") or "").lower()
        if style_name.startswith("heading") and (para.text or "").strip():
            flush()
            current_title = para.text.strip()
            current_parts = []
        elif para.text:
            current_parts.append(para.text)
    flush()

    if not segments:
        segments = [Segment(text="")]

    cp = doc.core_properties
    doc_meta = _drop_nulls({
        "title": cp.title,
        "author": cp.author,
        "subject": cp.subject,
        "keywords": cp.keywords,
        "last_modified_by": cp.last_modified_by,
        "revision": cp.revision,
        "created": _iso(cp.created),
        "modified": _iso(cp.modified),
    })
    return ExtractResult(segments=segments, metadata=doc_meta)


# ---------------------------------------------------------------------------
# XLSX
# ---------------------------------------------------------------------------

def _extract_xlsx(path: Path) -> ExtractResult:
    from openpyxl import load_workbook

    wb = load_workbook(str(path), read_only=True, data_only=True)
    segments: list[Segment] = []
    for idx, sheet in enumerate(wb.worksheets):
        parts: list[str] = []
        for row in sheet.iter_rows(values_only=True):
            cells = ["" if c is None else str(c) for c in row]
            parts.append("\t".join(cells))
        segments.append(Segment(
            text="\n".join(parts),
            page_number=idx + 1,
            section_title=sheet.title,
        ))

    props = wb.properties
    doc_meta = _drop_nulls({
        "title": props.title,
        "creator": props.creator,
        "subject": props.subject,
        "description": props.description,
        "keywords": props.keywords,
        "last_modified_by": props.lastModifiedBy,
        "created": _iso(props.created),
        "modified": _iso(props.modified),
        "sheet_names": [s.title for s in wb.worksheets],
    })
    return ExtractResult(segments=segments, metadata=doc_meta)


# ---------------------------------------------------------------------------
# HTML (also reused by the web fetcher via ``extract_html_from_string``)
# ---------------------------------------------------------------------------

def _extract_html(body: str) -> ExtractResult:
    return extract_html_from_string(body)


_HTML_HEADING_TAGS = {"h1", "h2", "h3"}


def extract_html_from_string(body: str) -> ExtractResult:
    from bs4 import BeautifulSoup, NavigableString, Tag

    soup = BeautifulSoup(body, "html.parser")

    doc_meta: dict = {}
    if soup.title and soup.title.string:
        doc_meta["title"] = soup.title.string.strip()
    for tag in soup.find_all("meta"):
        name = (tag.get("name") or tag.get("property") or "").lower()
        content = tag.get("content")
        if not name or not content:
            continue
        if name in {"description", "keywords", "author"}:
            doc_meta[name] = content.strip()
        elif name.startswith("og:"):
            doc_meta.setdefault("open_graph", {})[name[3:]] = content.strip()

    root = soup.body or soup
    for tag in root.find_all(["script", "style", "noscript"]):
        tag.decompose()

    segments: list[Segment] = []
    current_title: str | None = None
    current_parts: list[str] = []

    def flush() -> None:
        text = "\n".join(p for p in current_parts if p).strip()
        if text or current_title:
            segments.append(Segment(text=text, section_title=current_title))

    def inside_heading(node: NavigableString) -> bool:
        parent = node.parent
        while parent is not None and parent is not root:
            if getattr(parent, "name", "").lower() in _HTML_HEADING_TAGS:
                return True
            parent = parent.parent
        return False

    for element in root.descendants:
        if isinstance(element, Tag):
            if (element.name or "").lower() in _HTML_HEADING_TAGS:
                heading = element.get_text(" ", strip=True)
                if heading:
                    flush()
                    current_title = heading
                    current_parts = []
        elif isinstance(element, NavigableString):
            if inside_heading(element):
                continue
            s = str(element).strip()
            if s:
                current_parts.append(s)
    flush()

    if not segments:
        text = root.get_text("\n").strip()
        segments = [Segment(text=text)]

    return ExtractResult(segments=segments, metadata=_drop_nulls(doc_meta))


def extract_html_clean(body: str) -> ExtractResult:
    """Boilerplate-stripped HTML extraction via trafilatura.

    Pulls only the main content (drops nav, footers, cookie banners,
    sidebars) as markdown and reuses the markdown segmenter so section
    titles survive. Falls back to :func:`extract_html_from_string` when
    trafilatura can't find a main-content region.
    """
    import trafilatura

    markdown = trafilatura.extract(
        body,
        output_format="markdown",
        include_tables=True,
        include_links=False,
        favor_precision=True,
    )
    if not markdown or not markdown.strip():
        return extract_html_from_string(body)

    result = _extract_markdown(markdown)

    doc_meta = dict(result.metadata or {})
    try:
        meta = trafilatura.extract_metadata(body)
    except Exception:
        meta = None
    if meta is not None:
        for key, value in (
            ("title", meta.title),
            ("author", meta.author),
            ("description", meta.description),
            ("date", meta.date),
            ("sitename", meta.sitename),
        ):
            if value and not doc_meta.get(key):
                doc_meta[key] = value
    return ExtractResult(segments=result.segments, metadata=_drop_nulls(doc_meta))


# ---------------------------------------------------------------------------
# Markdown (frontmatter + optional first heading as title)
# ---------------------------------------------------------------------------

_MD_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_MD_H1_RE = re.compile(r"^\s*#\s+(.+?)\s*$", re.MULTILINE)
_MD_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)


def _extract_markdown(body: str) -> ExtractResult:
    doc_meta: dict = {}
    match = _MD_FRONTMATTER_RE.match(body)
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                doc_meta[k.strip()] = v.strip()
        body = body[match.end():]
    if "title" not in doc_meta:
        h1 = _MD_H1_RE.search(body)
        if h1:
            doc_meta["title"] = h1.group(1).strip()

    headings = list(_MD_HEADING_RE.finditer(body))
    if not headings:
        segments = [Segment(text=body.strip())] if body.strip() else [Segment(text="")]
    else:
        segments = []
        preamble = body[: headings[0].start()].strip()
        if preamble:
            segments.append(Segment(text=preamble))
        for i, m in enumerate(headings):
            end = headings[i + 1].start() if i + 1 < len(headings) else len(body)
            section_text = body[m.end():end].strip()
            segments.append(Segment(text=section_text, section_title=m.group(2).strip()))

    return ExtractResult(segments=segments, metadata=_drop_nulls(doc_meta))


# ---------------------------------------------------------------------------
# Plain text (heuristic heading detection: UPPERCASE short lines)
# ---------------------------------------------------------------------------

_TXT_HEADING_RE = re.compile(r"^[A-Z0-9][A-Z0-9 \-]{3,}$")


def _extract_plain_text(body: str) -> ExtractResult:
    segments: list[Segment] = []
    current_title: str | None = None
    current_parts: list[str] = []

    def flush() -> None:
        text = "\n".join(current_parts).strip()
        if text or current_title:
            segments.append(Segment(text=text, section_title=current_title))

    for line in body.splitlines():
        stripped = line.strip()
        if stripped and len(stripped) <= 80 and _TXT_HEADING_RE.match(stripped):
            flush()
            current_title = stripped
            current_parts = []
        else:
            current_parts.append(line)
    flush()

    if not segments:
        segments = [Segment(text=body)]
    return ExtractResult(segments=segments)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _drop_nulls(data: dict) -> dict:
    return {k: v for k, v in data.items() if v not in (None, "", [], {})}
