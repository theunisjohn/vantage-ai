"""LLM-as-judge for experiment trials.

One LLM call per (trial, question): score an answer for faithfulness,
relevance, and — when a reference answer exists — correctness, against the
context that retrieval actually surfaced. Modelled on
``app.agent.classifier`` (one-off call, defensive parsing, never raises into
the caller).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger

from ..llm.base import LLMClient, LLMProviderError
from ..llm.factory import build_completion_client
from ..orm.models.workspace import Workspace
from ..orm.repository import database as repo

logger = get_logger("EXPERIMENTS/JUDGE")

_TIMEOUT_SECONDS = 60.0

# Composite weights — quality-first. Operational metrics (tokens, latency) are
# surfaced separately as tie-breakers, not folded in here. When correctness is
# absent (no reference answer) its weight is redistributed across the rest.
_WEIGHTS = {"faithfulness": 0.5, "relevance": 0.3, "correctness": 0.2}

_SYSTEM = (
    "You are a strict evaluator of an AI assistant's answer for a retrieval-"
    "augmented QA system. You are given the user's QUESTION, the CONTEXT that "
    "was retrieved for the answer, the assistant's ANSWER, and optionally a "
    "REFERENCE answer. Score the answer on these axes, each from 0.0 to 1.0:\n"
    "- faithfulness: is every claim in the answer supported by the CONTEXT "
    "(no hallucination or unsupported claims)?\n"
    "- relevance: does the answer actually address the QUESTION?\n"
    "- correctness: when a REFERENCE answer is provided, how well does the "
    "ANSWER agree with it (0.0 = contradicts or omits the key facts, 1.0 = "
    "fully agrees)? An answer that declines or says 'I don't know' when the "
    "REFERENCE contains a real answer is INCORRECT — score it 0.0, do NOT use "
    "null. Use null ONLY when no REFERENCE answer is provided at all.\n"
    "Reply with a single JSON object and nothing else, of the form: "
    '{"faithfulness": <0..1>, "relevance": <0..1>, "correctness": <0..1 or null>, '
    '"rationale": "<one or two sentences>"}'
)


@dataclass
class JudgeScores:
    faithfulness: float | None
    relevance: float | None
    correctness: float | None
    rationale: str
    raw: dict


def composite_score(scores: JudgeScores) -> float | None:
    """Weighted blend of the judge axes. Correctness weight is redistributed
    proportionally when correctness is absent. Returns ``None`` when no axis
    scored (e.g. judge failed)."""
    parts: list[tuple[float, float]] = []
    if scores.faithfulness is not None:
        parts.append((_WEIGHTS["faithfulness"], scores.faithfulness))
    if scores.relevance is not None:
        parts.append((_WEIGHTS["relevance"], scores.relevance))
    if scores.correctness is not None:
        parts.append((_WEIGHTS["correctness"], scores.correctness))
    if not parts:
        return None
    total_w = sum(w for w, _ in parts)
    if total_w <= 0:
        return None
    return sum(w * v for w, v in parts) / total_w


def _clamp01(value: object) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, f))


def _parse_judge_output(content: str) -> JudgeScores:
    """Defensively parse the judge's JSON. Strips code fences and trailing
    prose; on any failure returns null scores with the raw text captured."""
    raw_text = (content or "").strip()
    text = raw_text
    if text.startswith("```"):
        # Drop a leading ```json / ``` fence and the trailing fence.
        text = text.split("```", 2)[1] if text.count("```") >= 2 else text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    # Narrow to the outermost JSON object if extra prose surrounds it.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("judge output is not a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        logger.log(f"judge: unparseable output ({exc!r}): {raw_text[:200]!r}")
        return JudgeScores(None, None, None, "judge output unparseable", {"raw": raw_text})
    return JudgeScores(
        faithfulness=_clamp01(data.get("faithfulness")),
        relevance=_clamp01(data.get("relevance")),
        correctness=_clamp01(data.get("correctness")),
        rationale=str(data.get("rationale") or ""),
        raw=data,
    )


async def _resolve_judge_client(
    db: AsyncSession,
    workspace: Workspace,
    *,
    judge_provider_id: uuid.UUID | None,
    http_timeout: float,
) -> LLMClient | None:
    """Prefer the experiment's explicit judge provider (recommended: a strong,
    independent model), else the workspace default. Mirrors
    classifier._resolve_classifier_client."""
    if judge_provider_id is not None:
        link = await repo.get_workspace_llm_provider_link(db, workspace.id, judge_provider_id)
        if link is not None:
            provider = await repo.get_llm_provider_by_id(db, judge_provider_id)
            if provider is not None:
                try:
                    return build_completion_client(provider, timeout=http_timeout)
                except Exception as exc:  # noqa: BLE001
                    logger.log(f"judge: build_completion_client failed: {exc!r}")

    link = await repo.get_default_workspace_llm_provider_link(db, workspace.id)
    if link is None:
        link = await repo.get_any_workspace_llm_provider_link(db, workspace.id)
    if link is None:
        return None
    provider = await repo.get_llm_provider_by_id(db, link.llm_provider_id)
    if provider is None:
        return None
    try:
        return build_completion_client(provider, timeout=http_timeout)
    except Exception as exc:  # noqa: BLE001
        logger.log(f"judge: build_completion_client failed: {exc!r}")
        return None


def _render_payload(
    question: str, reference_answer: str | None, answer: str, context: str,
) -> str:
    parts = [f"QUESTION:\n{question}", f"\nCONTEXT:\n{context or '(no context retrieved)'}"]
    parts.append(f"\nANSWER:\n{answer or '(empty answer)'}")
    if reference_answer:
        parts.append(f"\nREFERENCE:\n{reference_answer}")
    else:
        parts.append("\nREFERENCE:\n(none provided — set correctness to null)")
    return "\n".join(parts)


async def judge_answer(
    db: AsyncSession,
    *,
    workspace: Workspace,
    question: str,
    reference_answer: str | None,
    answer: str,
    retrieved_context: str,
    judge_provider_id: uuid.UUID | None,
    http_timeout: float = _TIMEOUT_SECONDS,
    llm_client_override: LLMClient | None = None,
) -> JudgeScores:
    """Score one answer. Never raises — judge/timeout failures degrade to
    null scores so the orchestrator records the result and moves on."""
    client = llm_client_override or await _resolve_judge_client(
        db, workspace, judge_provider_id=judge_provider_id, http_timeout=http_timeout,
    )
    if client is None:
        logger.log("judge: no LLM client available; returning null scores")
        return JudgeScores(None, None, None, "no judge client available", {})

    payload = _render_payload(question, reference_answer, answer, retrieved_context)
    try:
        response = await asyncio.wait_for(
            client.complete(
                messages=[{"role": "user", "content": payload}],
                system=_SYSTEM,
            ),
            timeout=http_timeout,
        )
    except (asyncio.TimeoutError, LLMProviderError) as exc:
        logger.log(f"judge: call failed ({exc!r})")
        return JudgeScores(None, None, None, f"judge failed: {exc}", {})
    except Exception as exc:  # noqa: BLE001
        logger.log(f"judge: unexpected error ({exc!r})")
        return JudgeScores(None, None, None, f"judge error: {exc}", {})

    return _parse_judge_output(response.content or "")


# ---------------------------------------------------------------------------
# Tool-trajectory judging (#3b)
# ---------------------------------------------------------------------------
#
# Scores HOW the agent used its tools, independent of the final answer. Only
# meaningful when the turn actually called tools — for tool-free turns the
# orchestrator skips this judge and leaves the scores null (not penalised).

_TRAJECTORY_WEIGHTS = {"tool_selection": 0.4, "tool_arguments": 0.3, "tool_efficiency": 0.3}

_TRAJECTORY_SYSTEM = (
    "You are a strict evaluator of how an AI agent used TOOLS to answer a "
    "question. You are given the QUESTION and the TOOL TRACE: the ordered list "
    "of tool calls the agent made, each with its name, arguments, and a short "
    "result/error. Score the agent's tool use on these axes, each 0.0 to 1.0:\n"
    "- tool_selection: did the agent call the RIGHT tools for this question "
    "(the ones that could actually retrieve the needed information), and avoid "
    "irrelevant ones?\n"
    "- tool_arguments: were the arguments well-formed and appropriate for each "
    "call (correct entity names/ids, sensible filters), versus malformed, "
    "guessed, or empty?\n"
    "- tool_efficiency: did the agent reach what it needed without redundant, "
    "repeated, or looping calls? Fewer well-targeted calls score higher; "
    "obvious repetition or error-retry loops score lower.\n"
    "Reply with a single JSON object and nothing else: "
    '{"tool_selection": <0..1>, "tool_arguments": <0..1>, '
    '"tool_efficiency": <0..1>, "rationale": "<one or two sentences>"}'
)


@dataclass
class TrajectoryScores:
    tool_selection: float | None
    tool_arguments: float | None
    tool_efficiency: float | None
    rationale: str
    raw: dict


def trajectory_composite(scores: "TrajectoryScores") -> float | None:
    """Weighted blend of the three trajectory axes; missing axes drop out and
    weights renormalise. None when nothing scored."""
    parts: list[tuple[float, float]] = []
    if scores.tool_selection is not None:
        parts.append((_TRAJECTORY_WEIGHTS["tool_selection"], scores.tool_selection))
    if scores.tool_arguments is not None:
        parts.append((_TRAJECTORY_WEIGHTS["tool_arguments"], scores.tool_arguments))
    if scores.tool_efficiency is not None:
        parts.append((_TRAJECTORY_WEIGHTS["tool_efficiency"], scores.tool_efficiency))
    if not parts:
        return None
    total_w = sum(w for w, _ in parts)
    return sum(w * v for w, v in parts) / total_w if total_w > 0 else None


def _parse_trajectory_output(content: str) -> TrajectoryScores:
    raw_text = (content or "").strip()
    text = raw_text
    if text.startswith("```"):
        text = text.split("```", 2)[1] if text.count("```") >= 2 else text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("trajectory output is not a JSON object")
    except (json.JSONDecodeError, ValueError) as exc:
        logger.log(f"judge(trajectory): unparseable output ({exc!r}): {raw_text[:200]!r}")
        return TrajectoryScores(None, None, None, "trajectory output unparseable", {"raw": raw_text})
    return TrajectoryScores(
        tool_selection=_clamp01(data.get("tool_selection")),
        tool_arguments=_clamp01(data.get("tool_arguments")),
        tool_efficiency=_clamp01(data.get("tool_efficiency")),
        rationale=str(data.get("rationale") or ""),
        raw=data,
    )


def _render_trace(tool_trace: list[dict]) -> str:
    """Render the tool trace compactly for the judge. Each entry is a dict with
    name / arguments / result / error (the orchestrator passes plain dicts)."""
    lines: list[str] = []
    for i, t in enumerate(tool_trace, start=1):
        name = t.get("name", "?")
        args = t.get("arguments")
        try:
            args_str = json.dumps(args, default=str)[:300]
        except Exception:  # noqa: BLE001
            args_str = str(args)[:300]
        err = t.get("error")
        result = (t.get("result") or "")
        outcome = f"ERROR: {err}" if err else f"result: {str(result)[:200]}"
        lines.append(f"{i}. {name}({args_str}) -> {outcome}")
    return "\n".join(lines)


async def judge_tool_trajectory(
    db: AsyncSession,
    *,
    workspace: Workspace,
    question: str,
    tool_trace: list[dict],
    judge_provider_id: uuid.UUID | None,
    http_timeout: float = _TIMEOUT_SECONDS,
    llm_client_override: LLMClient | None = None,
) -> TrajectoryScores:
    """Score the agent's tool trajectory. Never raises. Returns all-null when
    there were no tool calls (caller should skip persisting in that case) or
    when the judge is unavailable/fails."""
    if not tool_trace:
        return TrajectoryScores(None, None, None, "no tool calls", {})

    client = llm_client_override or await _resolve_judge_client(
        db, workspace, judge_provider_id=judge_provider_id, http_timeout=http_timeout,
    )
    if client is None:
        logger.log("judge(trajectory): no LLM client available; returning null scores")
        return TrajectoryScores(None, None, None, "no judge client available", {})

    payload = f"QUESTION:\n{question}\n\nTOOL TRACE:\n{_render_trace(tool_trace)}"
    try:
        response = await asyncio.wait_for(
            client.complete(
                messages=[{"role": "user", "content": payload}],
                system=_TRAJECTORY_SYSTEM,
            ),
            timeout=http_timeout,
        )
    except (asyncio.TimeoutError, LLMProviderError) as exc:
        logger.log(f"judge(trajectory): call failed ({exc!r})")
        return TrajectoryScores(None, None, None, f"trajectory judge failed: {exc}", {})
    except Exception as exc:  # noqa: BLE001
        logger.log(f"judge(trajectory): unexpected error ({exc!r})")
        return TrajectoryScores(None, None, None, f"trajectory judge error: {exc}", {})

    return _parse_trajectory_output(response.content or "")
