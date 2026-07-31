"""Consumer-dashboard "toy box" tools.

Four small utilities that operate on the trailing slice of a thread's
visible transcript:

- **humanizer** — rewrite the last assistant turn in a natural human voice.
- **visualizer** — turn the last assistant turn into a dashboard spec
  (KPIs + charts) that the frontend renders as SVG.
- **summarizer** — condense the last N turns into a short markdown brief.
- **formatter** (``build_export``) — download the last N turns as MD/PDF/PPTX.

The three LLM-backed tools are single-shot completions against the thread's
workspace provider — no agent loop, no tools, nothing persisted to the
thread. Export rendering is dependency-light: PyMuPDF's Story for PDF,
python-pptx for slides."""

import html
import io
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from ....agent.runner import _resolve_llm_provider
from ....llm.base import LLMProviderError
from ....llm.factory import build_completion_client
from ....orm.models.conversation import Thread
from ....orm.models.workspace import Workspace
from ....orm.pydantic.toybox import (
    MAX_TOYBOX_TURNS,
    ToyboxExportFormat,
    ToyboxTransformResponse,
    ToyboxTransformTool,
)
from .service import list_thread_messages

from app.core.logger import get_logger
logger = get_logger("CHAT/TOYBOX")

# Keep single-shot prompts well under context limits regardless of provider.
_MAX_PROMPT_CHARS = 30_000


# ---------------------------------------------------------------------------
# Transcript selection
# ---------------------------------------------------------------------------

def _strip_attachment_markers(content: str) -> str:
    """User messages carry inlined attachment payloads as
    ``[[attachment:name]]…[[/attachment]]`` / ``[[attachment-image:name]]``
    markers (see app/agent/attachments.py). Fold them back to a filename
    mention so exports and prompts don't drag megabytes of file text along."""
    out = re.sub(
        r"\n*\[\[attachment:([^\]]+)\]\][\s\S]*?\[\[/attachment\]\]",
        r" (attached: \1)",
        content,
    )
    out = re.sub(r"\n*\[\[attachment-image:([^\]]+)\]\]", r" (attached: \1)", out)
    return out.strip()


async def collect_visible_turns(
    db: AsyncSession, thread: Thread, turns: int,
) -> list[tuple[str, str]]:
    """Last ``turns`` visible messages as ``(role, text)``, oldest first.

    Mirrors the consumer chat surface: tool rows, system prompts, and empty
    assistant placeholders are dropped."""
    turns = max(1, min(int(turns), MAX_TOYBOX_TURNS))
    rows = await list_thread_messages(db, thread.id)
    visible = [
        (m.role, _strip_attachment_markers(m.content))
        for m in rows
        if m.role in ("user", "assistant") and (m.content or "").strip()
    ]
    if not visible:
        raise HTTPException(
            status_code=400,
            detail="This session has no messages to work with yet.",
        )
    return visible[-turns:]


def _last_assistant_text(visible: list[tuple[str, str]]) -> str:
    for role, text in reversed(visible):
        if role == "assistant":
            return text
    raise HTTPException(
        status_code=400,
        detail="No assistant reply to transform yet — ask something first.",
    )


def _transcript_block(visible: list[tuple[str, str]], agent_name: str) -> str:
    lines = []
    for role, text in visible:
        speaker = "User" if role == "user" else agent_name
        lines.append(f"{speaker}:\n{text}")
    return "\n\n".join(lines)[:_MAX_PROMPT_CHARS]


# ---------------------------------------------------------------------------
# LLM-backed transforms
# ---------------------------------------------------------------------------

_HUMANIZER_SYSTEM = (
    "You are an editor who rewrites AI-generated text so it reads like a "
    "thoughtful person wrote it. Keep every fact, number, and conclusion "
    "intact. Drop assistant mannerisms: no 'Certainly', no 'It's important "
    "to note', no exhaustive bullet cascades, no needless hedging or "
    "sign-off questions. Vary sentence length, prefer plain words, use "
    "contractions, and keep formatting minimal (paragraphs, the occasional "
    "list only where a list genuinely helps). Reply with the rewritten text "
    "only — no preamble, no commentary."
)

_SUMMARIZER_SYSTEM = (
    "You summarize chat excerpts. Produce a compact markdown brief: one or "
    "two sentences of overview, then a short bulleted list of the key "
    "points, decisions, numbers, and open questions that appear in the "
    "excerpt. Do not invent content that is not in the excerpt. Reply with "
    "the summary only."
)

_VISUALIZER_SYSTEM = (
    "You convert a chat reply into a compact dashboard specification. "
    "Respond with ONLY a JSON object (no markdown fences, no prose) with "
    "this shape:\n"
    "{\n"
    '  "title": string,\n'
    '  "kpis": [{"label": string, "value": string, "delta": string|null}],\n'
    '  "charts": [{"type": "bar"|"line"|"pie", "title": string, '
    '"labels": [string], "series": [{"name": string, "values": [number]}]}],\n'
    '  "highlights": [string]\n'
    "}\n"
    "Rules: extract numeric data into charts where it exists (each series' "
    "values must align with labels); use kpis for standalone figures; use "
    "highlights for the 2-5 key qualitative takeaways. Keep at most 4 kpis "
    "and 3 charts. If the text has no numeric data, return empty kpis and "
    "charts and put the essence in highlights. Never fabricate numbers."
)


async def _complete_once(
    db: AsyncSession,
    thread: Thread,
    *,
    system: str,
    user_content: str,
    llm_provider_id: uuid.UUID | None,
) -> str:
    provider = await _resolve_llm_provider(
        db, thread.workspace_id, llm_provider_id or thread.last_used_llm_provider_id,
    )
    try:
        client = build_completion_client(provider)
        response = await client.complete(
            [{"role": "user", "content": user_content[:_MAX_PROMPT_CHARS]}],
            system=system,
        )
    except LLMProviderError as exc:
        raise HTTPException(status_code=502, detail=f"LLM provider error: {exc}") from exc
    text = (response.content or "").strip()
    if not text:
        raise HTTPException(status_code=502, detail="The model returned an empty reply.")
    return text


def _coerce_str_list(value: Any, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(v) for v in value if isinstance(v, (str, int, float))][:limit]


def _sanitize_dashboard_spec(raw: Any) -> dict[str, Any] | None:
    """Reduce whatever JSON the model produced to the exact shape the
    frontend chart renderer expects; reject anything unusable."""
    if not isinstance(raw, dict):
        return None
    spec: dict[str, Any] = {
        "title": str(raw.get("title") or "Overview"),
        "kpis": [],
        "charts": [],
        "highlights": _coerce_str_list(raw.get("highlights"), 6),
    }
    for kpi in raw.get("kpis") or []:
        if not isinstance(kpi, dict) or "label" not in kpi or "value" not in kpi:
            continue
        delta = kpi.get("delta")
        spec["kpis"].append({
            "label": str(kpi["label"]),
            "value": str(kpi["value"]),
            "delta": str(delta) if delta not in (None, "") else None,
        })
        if len(spec["kpis"]) >= 4:
            break
    for chart in raw.get("charts") or []:
        if not isinstance(chart, dict) or chart.get("type") not in ("bar", "line", "pie"):
            continue
        labels = _coerce_str_list(chart.get("labels"), 24)
        series = []
        for s in chart.get("series") or []:
            if not isinstance(s, dict) or not isinstance(s.get("values"), list):
                continue
            values = [float(v) for v in s["values"] if isinstance(v, (int, float))]
            if values:
                series.append({"name": str(s.get("name") or ""), "values": values[: len(labels) or 24]})
        if labels and series:
            spec["charts"].append({
                "type": chart["type"],
                "title": str(chart.get("title") or ""),
                "labels": labels,
                "series": series[:4],
            })
        if len(spec["charts"]) >= 3:
            break
    if not (spec["kpis"] or spec["charts"] or spec["highlights"]):
        return None
    return spec


def _parse_model_json(text: str) -> Any | None:
    """Models occasionally wrap JSON in fences or prose despite instructions;
    peel the first {...} block out before giving up."""
    candidates = [text]
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        candidates.append(fence.group(1))
    brace = re.search(r"\{[\s\S]*\}", text)
    if brace:
        candidates.append(brace.group(0))
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
    return None


async def run_transform(
    db: AsyncSession,
    thread: Thread,
    workspace: Workspace,
    *,
    tool: ToyboxTransformTool,
    turns: int,
    llm_provider_id: uuid.UUID | None,
) -> ToyboxTransformResponse:
    if tool == "humanizer":
        visible = await collect_visible_turns(db, thread, MAX_TOYBOX_TURNS)
        text = await _complete_once(
            db, thread,
            system=_HUMANIZER_SYSTEM,
            user_content=_last_assistant_text(visible),
            llm_provider_id=llm_provider_id,
        )
        return ToyboxTransformResponse(tool=tool, kind="markdown", content=text)

    if tool == "summarizer":
        visible = await collect_visible_turns(db, thread, turns)
        text = await _complete_once(
            db, thread,
            system=_SUMMARIZER_SYSTEM,
            user_content=_transcript_block(visible, workspace.name),
            llm_provider_id=llm_provider_id,
        )
        return ToyboxTransformResponse(tool=tool, kind="markdown", content=text)

    # visualizer
    visible = await collect_visible_turns(db, thread, MAX_TOYBOX_TURNS)
    text = await _complete_once(
        db, thread,
        system=_VISUALIZER_SYSTEM,
        user_content=_last_assistant_text(visible),
        llm_provider_id=llm_provider_id,
    )
    spec = _sanitize_dashboard_spec(_parse_model_json(text))
    if spec is None:
        logger.log("Visualizer returned unusable JSON; falling back to markdown")
        return ToyboxTransformResponse(tool=tool, kind="markdown", content=text)
    return ToyboxTransformResponse(tool=tool, kind="dashboard", spec=spec)


# ---------------------------------------------------------------------------
# Formatter — file export
# ---------------------------------------------------------------------------

def _speaker(role: str, agent_name: str) -> str:
    return "You" if role == "user" else agent_name


def _export_markdown(visible: list[tuple[str, str]], agent_name: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts = [f"# Vantage chat export", f"_Agent: {agent_name} · exported {stamp}_", ""]
    for role, text in visible:
        parts.append(f"## {_speaker(role, agent_name)}")
        parts.append(text)
        parts.append("")
    return "\n".join(parts)


# Minimal markdown→HTML for the PDF renderer. Mirrors the frontend subset
# (headings, bold/italic, inline code, fenced code, lists, blockquotes) and
# escapes everything else — transcript text is untrusted.
def _markdown_to_html(src: str) -> str:
    blocks: list[str] = []

    def stash_block(match: re.Match) -> str:
        blocks.append(f"<pre>{html.escape(match.group(2).rstrip())}</pre>")
        return f"\x00BLOCK{len(blocks) - 1}\x00"

    text = re.sub(r"```[ \t]*([\w-]*)\n?([\s\S]*?)```", stash_block, src)

    def inline(escaped: str) -> str:
        out = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
        out = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)
        out = re.sub(r"(^|[^*])\*([^*\n]+)\*", r"\1<i>\2</i>", out)
        return out

    out: list[str] = []
    para: list[str] = []
    list_open = False

    def flush_para() -> None:
        nonlocal para
        if para:
            out.append(f"<p>{inline(html.escape(' '.join(para)))}</p>")
            para = []

    def close_list() -> None:
        nonlocal list_open
        if list_open:
            out.append("</ul>")
            list_open = False

    for line in text.splitlines():
        line = line.rstrip()
        block = re.fullmatch(r"\x00BLOCK(\d+)\x00", line.strip())
        if block:
            flush_para(); close_list()
            out.append(blocks[int(block.group(1))])
            continue
        if not line.strip():
            flush_para(); close_list()
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            flush_para(); close_list()
            level = min(len(heading.group(1)) + 2, 6)  # demote: h1 is the doc title
            out.append(f"<h{level}>{inline(html.escape(heading.group(2)))}</h{level}>")
            continue
        quote = re.match(r"^>\s?(.*)$", line)
        if quote:
            flush_para(); close_list()
            out.append(f"<blockquote>{inline(html.escape(quote.group(1)))}</blockquote>")
            continue
        item = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)$", line)
        if item:
            flush_para()
            if not list_open:
                out.append("<ul>")
                list_open = True
            out.append(f"<li>{inline(html.escape(item.group(1)))}</li>")
            continue
        close_list()
        para.append(line.strip())

    flush_para(); close_list()
    return "\n".join(out)


_PDF_CSS = """
body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.5; color: #1c1c1c; }
h1 { font-size: 19pt; margin: 0 0 2pt; }
h3, h4, h5, h6 { margin: 10pt 0 3pt; }
p.meta { color: #6b6b6b; font-size: 9pt; margin: 0 0 14pt; }
p.speaker { color: #6b3fa0; font-weight: bold; font-size: 9pt;
            letter-spacing: 1pt; margin: 14pt 0 3pt; }
p { margin: 0 0 6pt; }
pre, code { font-family: monospace; font-size: 9pt; }
pre { background-color: #f2f2f2; padding: 6pt; margin: 0 0 6pt; }
blockquote { margin: 0 0 6pt 10pt; color: #555555; }
ul { margin: 0 0 6pt; }
"""


def _export_pdf(visible: list[tuple[str, str]], agent_name: str) -> bytes:
    import pymupdf as fitz

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts = [
        f"<h1>Vantage chat export</h1>",
        f"<p class='meta'>Agent: {html.escape(agent_name)} · exported {stamp}</p>",
    ]
    for role, text in visible:
        parts.append(f"<p class='speaker'>{html.escape(_speaker(role, agent_name).upper())}</p>")
        parts.append(_markdown_to_html(text))

    story = fitz.Story(html="".join(parts), user_css=_PDF_CSS)
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (42, 42, -42, -42)
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Visualizer — dashboard spec → PDF
# ---------------------------------------------------------------------------
# The modal renders the spec as SVG in the browser; the stored artifact is a
# PDF of the same dashboard, drawn with PyMuPDF vector primitives (Story has
# no SVG support). Geometry and palette mirror ToyBoxPanel.svelte.

_VIZ_CHART_COLORS = ["#6366f1", "#f59e0b", "#10b981", "#ec4899", "#38bdf8"]
_VIZ_INK = "#1c1c1c"
_VIZ_MUTED = "#77777f"
_VIZ_BORDER = "#d9d9de"
_VIZ_ACCENT = "#6366f1"


def _rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))


def _tint(hex_color: str, alpha: float) -> tuple[float, float, float]:
    """``color-mix(in srgb, color alpha%, white)`` — the KPI box fill."""
    r, g, b = _rgb(hex_color)
    return tuple(alpha * c + (1 - alpha) for c in (r, g, b))


def render_dashboard_pdf(spec: dict[str, Any]) -> bytes:
    import math

    import pymupdf as fitz

    margin = 42
    page_rect = fitz.paper_rect("a4")
    content_w = page_rect.width - 2 * margin
    x0 = margin

    doc = fitz.open()
    state = {"page": None, "y": float(margin)}

    def page() -> "fitz.Page":
        return state["page"]

    def ensure(height: float) -> None:
        if state["page"] is None or state["y"] + height > page_rect.height - margin:
            state["page"] = doc.new_page(
                width=page_rect.width, height=page_rect.height
            )
            state["y"] = float(margin)

    def text(x: float, size: float, content: str, *, font="helv", color=_VIZ_INK,
             max_w: float | None = None, centered_at: float | None = None) -> None:
        """One line at the current cursor; y advances separately."""
        if max_w is not None:
            while content and fitz.get_text_length(content, font, size) > max_w:
                content = content[:-2].rstrip() + "…"
        if centered_at is not None:
            x = centered_at - fitz.get_text_length(content, font, size) / 2
        page().insert_text((x, state["y"] + size), content, fontsize=size,
                           fontname=font, color=_rgb(color))

    # ---- Header -----------------------------------------------------------
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ensure(46)
    text(x0, 17, str(spec.get("title") or "Overview"), font="hebo")
    state["y"] += 25
    text(x0, 9, f"Visualizer · exported {stamp}", color=_VIZ_MUTED)
    state["y"] += 21

    # ---- KPI boxes ----------------------------------------------------------
    kpis = spec.get("kpis") or []
    if kpis:
        gap = 10
        per_row = min(4, len(kpis))
        box_w = (content_w - gap * (per_row - 1)) / per_row
        box_h = 50
        for start in range(0, len(kpis), per_row):
            ensure(box_h + gap)
            for col, kpi in enumerate(kpis[start : start + per_row]):
                bx = x0 + col * (box_w + gap)
                rect = fitz.Rect(bx, state["y"], bx + box_w, state["y"] + box_h)
                page().draw_rect(rect, color=_rgb(_VIZ_BORDER),
                                 fill=_tint(_VIZ_ACCENT, 0.06), width=0.8)
                inner_w = box_w - 16
                y_save = state["y"]
                state["y"] = y_save + 8
                text(bx + 8, 13, str(kpi.get("value", "")), font="hebo",
                     color=_VIZ_ACCENT, max_w=inner_w)
                state["y"] = y_save + 25
                text(bx + 8, 7.5, str(kpi.get("label", "")), color=_VIZ_MUTED,
                     max_w=inner_w)
                if kpi.get("delta"):
                    state["y"] = y_save + 36
                    text(bx + 8, 7.5, str(kpi["delta"]), font="hebo", max_w=inner_w)
                state["y"] = y_save
            state["y"] += box_h + gap
        state["y"] += 4

    # ---- Charts -------------------------------------------------------------
    plot_h = 180
    pad_top, pad_bottom = 6, 20
    for chart in spec.get("charts") or []:
        labels = [str(l) for l in chart.get("labels") or []]
        series = chart.get("series") or []
        ctype = chart.get("type")
        n = len(labels)
        if not (n and series):
            continue
        legend = ctype == "pie" or len(series) > 1
        block_h = 16 + plot_h + (16 if legend else 0) + 12
        ensure(block_h)

        if chart.get("title"):
            text(x0, 9, str(chart["title"]), font="hebo", color=_VIZ_MUTED,
                 max_w=content_w)
        state["y"] += 16
        top = state["y"]

        all_values = [float(v) for s in series for v in s.get("values", [])]
        vmin = min(0.0, *all_values)
        vmax = max(0.0, *all_values)
        if vmax == vmin:
            vmax = vmin + 1

        def y_for(v: float) -> float:
            usable = plot_h - pad_top - pad_bottom
            return top + pad_top + usable * (1 - (v - vmin) / (vmax - vmin))

        def x_ticks(x_of) -> None:
            every = max(1, math.ceil(n / 8))
            y_save = state["y"]
            state["y"] = top + plot_h - pad_bottom + 5
            for i in range(0, n, every):
                lbl = labels[i] if len(labels[i]) <= 12 else labels[i][:11] + "…"
                text(0, 7, lbl, color=_VIZ_MUTED, centered_at=x_of(i))
            state["y"] = y_save

        if ctype == "bar":
            group_w = content_w / n
            bar_w = max(2.0, group_w * 0.7 / len(series))
            baseline = y_for(0)
            page().draw_line(fitz.Point(x0, baseline),
                             fitz.Point(x0 + content_w, baseline),
                             color=_rgb(_VIZ_BORDER), width=0.8)
            for si, s in enumerate(series):
                color = _rgb(_VIZ_CHART_COLORS[si % len(_VIZ_CHART_COLORS)])
                for i, v in enumerate(list(s.get("values", []))[:n]):
                    bx = x0 + i * group_w + group_w * 0.15 + si * bar_w
                    by = y_for(float(v))
                    y_top = min(by, baseline)
                    page().draw_rect(
                        fitz.Rect(bx, y_top, bx + bar_w,
                                  y_top + max(1.0, abs(baseline - by))),
                        color=None, fill=color)
            x_ticks(lambda i: x0 + i * group_w + group_w / 2)

        elif ctype == "line":
            step = content_w / (n - 1) if n > 1 else 0.0
            page().draw_line(
                fitz.Point(x0, top + plot_h - pad_bottom),
                fitz.Point(x0 + content_w, top + plot_h - pad_bottom),
                color=_rgb(_VIZ_BORDER), width=0.8)
            for si, s in enumerate(series):
                color = _rgb(_VIZ_CHART_COLORS[si % len(_VIZ_CHART_COLORS)])
                pts = [fitz.Point(x0 + i * step, y_for(float(v)))
                       for i, v in enumerate(list(s.get("values", []))[:n])]
                if len(pts) > 1:
                    page().draw_polyline(pts, color=color, width=1.6)
                for p in pts:
                    page().draw_circle(p, 2.1, color=None, fill=color)
            x_ticks(lambda i: x0 + i * step)

        else:  # pie — first series only, like the modal
            values = [max(0.0, float(v)) for v in series[0].get("values", [])]
            total = sum(values)
            if total > 0:
                center = fitz.Point(x0 + content_w / 2,
                                    top + (plot_h - pad_bottom) / 2 + 2)
                radius = (plot_h - pad_bottom) / 2 - 8
                angle = -90.0
                shape = page().new_shape()
                for i, v in enumerate(values):
                    sweep = v / total * 360
                    color = _rgb(_VIZ_CHART_COLORS[i % len(_VIZ_CHART_COLORS)])
                    if sweep <= 0:
                        continue
                    if sweep >= 360 - 1e-4:
                        shape.draw_circle(center, radius)
                    else:
                        start = fitz.Point(
                            center.x + radius * math.cos(math.radians(angle)),
                            center.y + radius * math.sin(math.radians(angle)))
                        # Negative beta = clockwise from the start point, the
                        # same direction the modal's SVG slices sweep.
                        shape.draw_sector(center, start, -sweep, fullSector=True)
                        angle += sweep
                    shape.finish(color=(1, 1, 1), fill=color, width=1,
                                 closePath=True)
                shape.commit()

        state["y"] = top + plot_h

        if legend:
            entries = (labels[: len(series[0].get("values", []))] if ctype == "pie"
                       else [s.get("name") or f"Series {i + 1}"
                             for i, s in enumerate(series)])
            lx = x0
            for i, entry in enumerate(entries):
                entry = str(entry)
                w = fitz.get_text_length(entry, "helv", 8) + 14
                if lx + w > x0 + content_w and lx > x0:
                    break  # single legend row, like the compact modal
                color = _rgb(_VIZ_CHART_COLORS[i % len(_VIZ_CHART_COLORS)])
                page().draw_rect(
                    fitz.Rect(lx, state["y"] + 2, lx + 6, state["y"] + 8),
                    color=None, fill=color)
                text(lx + 9, 8, entry, color=_VIZ_MUTED)
                lx += w + 8
            state["y"] += 16
        state["y"] += 12

    # ---- Highlights -----------------------------------------------------------
    highlights = [str(h) for h in spec.get("highlights") or []]
    if highlights:
        ensure(30)
        text(x0, 11, "Highlights", font="hebo")
        state["y"] += 18
        for hl in highlights:
            est_h = (math.ceil(len(hl) / 80) + 1) * 13
            ensure(est_h)
            page().draw_circle(fitz.Point(x0 + 3, state["y"] + 6.5), 1.5,
                               color=None, fill=_rgb(_VIZ_ACCENT))
            box = fitz.Rect(x0 + 12, state["y"], x0 + content_w,
                            state["y"] + est_h + 26)
            leftover = page().insert_textbox(box, hl, fontsize=9.5,
                                             fontname="helv", color=_rgb(_VIZ_INK))
            state["y"] += max(13.0, box.height - max(0.0, leftover)) + 3

    return doc.tobytes()


# python-pptx text frames don't paginate, so long turns are split across
# slides on paragraph boundaries at roughly this many characters.
_PPTX_CHARS_PER_SLIDE = 900


def _chunk_for_slides(text: str) -> list[str]:
    paragraphs = [p for p in text.split("\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for p in paragraphs:
        candidate = f"{current}\n{p}" if current else p
        if len(candidate) > _PPTX_CHARS_PER_SLIDE and current:
            chunks.append(current)
            current = p
        else:
            current = candidate
        while len(current) > _PPTX_CHARS_PER_SLIDE:
            chunks.append(current[:_PPTX_CHARS_PER_SLIDE])
            current = current[_PPTX_CHARS_PER_SLIDE:]
    if current:
        chunks.append(current)
    return chunks or [""]


def _export_pptx(visible: list[tuple[str, str]], agent_name: str) -> bytes:
    from pptx import Presentation
    from pptx.util import Pt

    prs = Presentation()
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "Vantage chat export"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    title_slide.placeholders[1].text = f"Agent: {agent_name}\nExported {stamp}"

    content_layout = prs.slide_layouts[1]  # Title and Content
    for role, text in visible:
        chunks = _chunk_for_slides(text)
        for i, chunk in enumerate(chunks):
            slide = prs.slides.add_slide(content_layout)
            suffix = f" ({i + 1}/{len(chunks)})" if len(chunks) > 1 else ""
            slide.shapes.title.text = _speaker(role, agent_name) + suffix
            body = slide.placeholders[1].text_frame
            body.word_wrap = True
            lines = chunk.split("\n")
            body.text = lines[0]
            for extra in lines[1:]:
                body.add_paragraph().text = extra
            for paragraph in body.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(14)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


_EXPORT_MIME = {
    "md": "text/markdown; charset=utf-8",
    "pdf": "application/pdf",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


async def build_export(
    db: AsyncSession,
    thread: Thread,
    workspace: Workspace,
    *,
    format: ToyboxExportFormat,
    turns: int,
) -> tuple[bytes, str, str]:
    """Render the last ``turns`` visible messages to a file.

    Returns ``(payload, mime, filename)``."""
    visible = await collect_visible_turns(db, thread, turns)
    agent_name = workspace.name

    if format == "md":
        payload = _export_markdown(visible, agent_name).encode("utf-8")
    elif format == "pdf":
        payload = _export_pdf(visible, agent_name)
    else:
        payload = _export_pptx(visible, agent_name)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    filename = f"vantage-chat-{stamp}.{format}"
    return payload, _EXPORT_MIME[format], filename
