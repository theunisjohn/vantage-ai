"""Web-search workspace skill.

Today the only wired adapter is SearXNG: a self-hosted (or any other)
SearXNG instance reachable over HTTP, returning JSON via its ``format=json``
query parameter. The skill exposes one ``web_search__<slug>`` tool per
configured Skill row; the LLM calls it with a free-text ``query`` plus
optional ``max_results`` / ``time_range`` arguments.

Why one HTTP call per invocation: SearXNG is request-scoped and stateless
on our side (we don't hold connections open), which mirrors the SQL skill's
per-call engine lifecycle. Errors come back as a JSON ``{"error": ...}``
string so the agent runner's tool-error path treats them the same as
SQL / MCP failures.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx

from ...core.logger import get_logger
from ...orm.models.workspace import Skill
from ..tool import FunctionTool, Tool, ToolContext

logger = get_logger("AGENT/SKILL/WEB")

# Same slugging rule used by the SQL + MCP skills so tool names stay
# LLM-friendly (no spaces, no dialect-reserved chars).
_SLUG_RE = re.compile(r"[^a-zA-Z0-9_]+")

_DEFAULT_MAX_RESULTS = 8
_MAX_RESULTS_CAP = 25
_DEFAULT_TIMEOUT_SECONDS = 15
_MAX_TIMEOUT_SECONDS = 60
_VALID_TIME_RANGES = {"day", "week", "month", "year"}

# SearXNG ships these categories out of the box. Operators occasionally
# enable custom ones — we don't reject those, we just don't surface them in
# the form. Validation here is best-effort: anything not in the set is
# dropped with a log so a typo doesn't silently neutralise the query.
_VALID_CATEGORIES = {
    "general",
    "news",
    "it",
    "science",
    "social_media",
    "images",
    "videos",
    "files",
    "music",
    "map",
}
_MAX_PAGENO = 10

# Tavily-specific constants. Their REST API lives at a single host with
# token auth; depth/topic enums are tight, so we validate them up front
# rather than letting the API surface a 400 mid-conversation.
_TAVILY_API_URL = "https://api.tavily.com/search"
_VALID_TAVILY_DEPTHS = {"basic", "advanced"}
_VALID_TAVILY_TOPICS = {"general", "news"}
# Tavily accepts the same time-range vocabulary SearXNG does, so we reuse
# _VALID_TIME_RANGES rather than maintaining a parallel set.


def _slug(name: str) -> str:
    out = _SLUG_RE.sub("_", (name or "web").strip().lower()).strip("_")
    return out or "web"


def _coerce_int(value: Any, *, default: int, minimum: int, maximum: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, n))


def _parse_csv_list(value: Any) -> list[str]:
    """Split a comma-separated string (or pre-split list) into a clean list,
    preserving order and dropping duplicates / empties. Used for the
    ``engines`` and ``categories`` config + tool args."""
    if value is None:
        return []
    if isinstance(value, list):
        items = [str(v) for v in value]
    elif isinstance(value, str):
        items = value.split(",")
    else:
        items = [str(value)]
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        s = raw.strip()
        if not s:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


# ---------------------------------------------------------------------------
# Public entry — called by the per-turn skill dispatcher in registry.py.
# ---------------------------------------------------------------------------


def build_web_skill_tools(skill: Skill) -> list[Tool]:
    """Return one FunctionTool per web-search Skill row.

    SearXNG and Tavily both produce real tools. Other values (e.g.
    ``"duck"``) are accepted by the registry but silently produce zero
    tools — same convention as a freshly-saved MCP skill without a
    discovery cache. The agent runner notices the empty list and the LLM
    won't see a web tool at all.
    """
    config = skill.config or {}
    service_type = str(config.get("service_type") or "").strip().lower()
    if service_type == "searxng":
        return [_build_searxng_tool(skill)]
    if service_type == "tavily":
        return [_build_tavily_tool(skill)]
    if service_type:
        logger.log(
            f"web skill {skill.id}: service_type={service_type!r} has no "
            f"backend adapter; skipping tool registration.",
        )
    return []


# ---------------------------------------------------------------------------
# SearXNG adapter
# ---------------------------------------------------------------------------


def _build_searxng_tool(skill: Skill) -> FunctionTool:
    config = skill.config or {}
    base_url = str(config.get("base_url") or "").strip().rstrip("/")
    api_key = str(config.get("api_key") or "").strip()
    default_max = _coerce_int(
        config.get("max_results"),
        default=_DEFAULT_MAX_RESULTS,
        minimum=1,
        maximum=_MAX_RESULTS_CAP,
    )
    timeout_seconds = _coerce_int(
        config.get("timeout_seconds"),
        default=_DEFAULT_TIMEOUT_SECONDS,
        minimum=1,
        maximum=_MAX_TIMEOUT_SECONDS,
    )
    default_language = str(config.get("default_language") or "en").strip() or "en"
    safesearch = _coerce_int(
        config.get("safesearch"), default=1, minimum=0, maximum=2,
    )
    # Operator-set preferences. Empty list == "let SearXNG use the instance
    # default"; we only include the param in the request when populated.
    default_engines = _parse_csv_list(config.get("engines"))
    default_categories_raw = _parse_csv_list(config.get("categories"))
    default_categories: list[str] = []
    for c in default_categories_raw:
        if c.lower() in _VALID_CATEGORIES:
            default_categories.append(c.lower())
        else:
            logger.log(
                f"web/searxng skill {skill.id}: dropping unknown "
                f"category={c!r} from configured defaults.",
            )
    # Inverse of ``engines``: explicitly turn engines off. Some public
    # mirrors honour disable but not enable, so this is a separate lever.
    default_disabled_engines = _parse_csv_list(config.get("disabled_engines"))
    default_enabled_plugins = _parse_csv_list(config.get("enabled_plugins"))
    default_disabled_plugins = _parse_csv_list(config.get("disabled_plugins"))
    slug = _slug(skill.name or "web")

    async def search(args: dict[str, Any], ctx: ToolContext) -> str:
        # Accept ``query`` (preferred) or fall back to the user's most-
        # recent message so the LLM can still trigger a search when it
        # forgets to populate the arg — matches the SQL skill's leniency.
        query = str(args.get("query") or ctx.user_query or "").strip()
        if not query:
            return json.dumps({"error": "query is required"})
        if not base_url:
            return json.dumps({
                "error": "SearXNG base_url is not configured on this web skill",
            })

        max_results = _coerce_int(
            args.get("max_results"),
            default=default_max,
            minimum=1,
            maximum=_MAX_RESULTS_CAP,
        )
        params: dict[str, Any] = {
            "q": query,
            "format": "json",
            "language": default_language,
            "safesearch": safesearch,
        }
        raw_time_range = args.get("time_range")
        if isinstance(raw_time_range, str):
            normalised = raw_time_range.strip().lower()
            if normalised in _VALID_TIME_RANGES:
                params["time_range"] = normalised
            elif normalised:
                logger.log(
                    f"web/searxng: ignoring unknown time_range={raw_time_range!r}",
                )

        # Engine pinning — per-call override wins, else the skill default.
        # When neither is set we omit the param so SearXNG falls back to
        # its instance configuration.
        engines = _parse_csv_list(args.get("engines")) or default_engines
        if engines:
            params["engines"] = ",".join(engines)

        # Categories — same precedence model; unknown names are dropped.
        category_override = _parse_csv_list(args.get("categories"))
        if category_override:
            chosen = [c.lower() for c in category_override if c.lower() in _VALID_CATEGORIES]
            if not chosen:
                logger.log(
                    f"web/searxng: tool-arg categories={category_override!r} "
                    "had no recognised entries; using skill defaults instead.",
                )
                chosen = default_categories
        else:
            chosen = default_categories
        if chosen:
            params["categories"] = ",".join(chosen)

        # Disabled engines / plugins — same precedence as engines/categories.
        # SearXNG accepts comma-separated lists on the same field names the
        # /preferences URL uses, so a paste from the browser's prefs panel
        # works as-is.
        disabled_engines = (
            _parse_csv_list(args.get("disabled_engines")) or default_disabled_engines
        )
        if disabled_engines:
            params["disabled_engines"] = ",".join(disabled_engines)
        enabled_plugins = (
            _parse_csv_list(args.get("enabled_plugins")) or default_enabled_plugins
        )
        if enabled_plugins:
            params["enabled_plugins"] = ",".join(enabled_plugins)
        disabled_plugins = (
            _parse_csv_list(args.get("disabled_plugins")) or default_disabled_plugins
        )
        if disabled_plugins:
            params["disabled_plugins"] = ",".join(disabled_plugins)

        # Pagination — only honoured per-call. 1-based to match SearXNG.
        pageno = _coerce_int(
            args.get("pageno"), default=1, minimum=1, maximum=_MAX_PAGENO,
        )
        if pageno > 1:
            params["pageno"] = pageno

        # We POST the form rather than GETting it. Mirrors what the SearXNG
        # web UI does, and matters on public mirrors: most rate-limit /
        # truncate / refuse JSON for ``GET /search`` to deter scrapers,
        # while POST is treated as a real user form submission and gets
        # the full result mix. The wire format is plain
        # application/x-www-form-urlencoded with the same field names —
        # no other code in the closure has to know about the switch.
        headers: dict[str, str] = {"accept": "application/json"}
        if api_key:
            headers["authorization"] = f"Bearer {api_key}"

        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await asyncio.wait_for(
                    client.post(
                        f"{base_url}/search",
                        data=params,
                        headers=headers,
                    ),
                    timeout=timeout_seconds,
                )
        except asyncio.TimeoutError:
            return json.dumps({
                "error": f"SearXNG request timed out after {timeout_seconds}s",
                "query": query,
            })
        except httpx.HTTPError as exc:
            return json.dumps({
                "error": f"SearXNG transport error: {exc}",
                "query": query,
            })

        if resp.status_code >= 400:
            # Surface a short snippet so the operator can chase 4xx (e.g. an
            # auth proxy rejecting the bearer) without us drowning the LLM
            # in an HTML error page.
            return json.dumps({
                "error": f"SearXNG returned HTTP {resp.status_code}",
                "snippet": (resp.text or "")[:300],
                "query": query,
            })

        try:
            data = resp.json()
        except ValueError:
            return json.dumps({
                "error": "SearXNG response was not valid JSON",
                "snippet": (resp.text or "")[:300],
                "query": query,
            })

        results = _shape_searxng_results(data, limit=max_results)
        return json.dumps({
            "query": query,
            "result_count": len(results),
            "results": results,
        }, default=str)

    return FunctionTool(
        name=f"web_search__{slug}",
        description=(
            f"Search the live web via the configured SearXNG instance "
            f"'{skill.name}'. PREFER THIS TOOL for any question that needs "
            "fresh public-internet information — current events, recent "
            "product releases, news, definitions of things that may have "
            "changed since model training. Do NOT use it for the user's "
            "private documents (those go through the rag_*/graph_* "
            "retrievers) or for structured database lookups (use the "
            "sql_query__* tool instead). Returns a ranked list of "
            "{title, url, snippet} hits."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Free-text web search query. Be specific — names, "
                        "places, dates, jargon, all help."
                    ),
                },
                "max_results": {
                    "type": "integer",
                    "description": (
                        f"Maximum hits to return, 1-{_MAX_RESULTS_CAP}. "
                        f"Defaults to the skill's configured value ({default_max})."
                    ),
                },
                "time_range": {
                    "type": "string",
                    "enum": sorted(_VALID_TIME_RANGES),
                    "description": (
                        "Optional freshness filter. Omit for all-time "
                        "results; set when the question is explicitly "
                        "time-sensitive."
                    ),
                },
                "categories": {
                    "type": "string",
                    "description": (
                        "Comma-separated SearXNG categories to restrict the "
                        f"search to. Allowed: {', '.join(sorted(_VALID_CATEGORIES))}. "
                        "Omit to use the skill's configured default "
                        f"({', '.join(default_categories) or 'instance default'})."
                    ),
                },
                "engines": {
                    "type": "string",
                    "description": (
                        "Comma-separated SearXNG engine names to pin the "
                        "search to (e.g. 'google,duckduckgo,wikipedia'). Use "
                        "to bias toward authoritative sources or skip "
                        "noisy ones. Omit to use the skill's configured "
                        f"default ({', '.join(default_engines) or 'instance default'})."
                    ),
                },
                "pageno": {
                    "type": "integer",
                    "description": (
                        f"Result page (1-{_MAX_PAGENO}). Use when the first "
                        "page is dominated by stale or low-quality hits."
                    ),
                },
            },
            "required": ["query"],
        },
        fn=search,
    )


def _shape_searxng_results(
    payload: dict[str, Any], *, limit: int,
) -> list[dict[str, Any]]:
    """Convert SearXNG's verbose JSON into a flat list of LLM-readable hits.

    SearXNG's ``results`` array carries per-engine metadata we don't need.
    We keep only the human-facing fields and truncate to ``limit`` so the
    tool reply stays under the model's context budget.
    """
    raw = payload.get("results")
    if not isinstance(raw, list):
        return []
    shaped: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("url") or "").strip()
        title = str(entry.get("title") or "").strip()
        snippet = str(entry.get("content") or "").strip()
        if not url and not title:
            continue
        shaped.append({
            "title": title or None,
            "url": url or None,
            "snippet": snippet or None,
            # SearXNG returns a list of engine names that produced the
            # result; useful for the LLM to gauge consensus.
            "engines": entry.get("engines") or None,
            "score": entry.get("score"),
        })
        if len(shaped) >= limit:
            break
    return shaped


# ---------------------------------------------------------------------------
# Tavily adapter
# ---------------------------------------------------------------------------


def _build_tavily_tool(skill: Skill) -> FunctionTool:
    """Build a Tavily-backed FunctionTool from a web Skill row.

    Tavily's REST API takes a single JSON POST to
    ``https://api.tavily.com/search``. Auth is a bearer header. Quality
    knobs we expose:

    - ``search_depth`` (basic | advanced) — operator default, LLM override.
      Advanced is ~2 credits per call vs ~1 for basic, but pulls more
      context per hit.
    - ``topic`` (general | news) — operator default, LLM override.
    - ``include_domains`` / ``exclude_domains`` — operator default + LLM
      override. These are the strongest production-quality levers.
    - ``time_range`` (day/week/month/year) — LLM-only; same vocabulary as
      the SearXNG branch.

    We deliberately do NOT request ``include_answer``: we want the agent's
    own LLM to synthesise from the raw hits rather than be biased by
    Tavily's pre-summary.
    """
    config = skill.config or {}
    api_key = str(config.get("api_key") or "").strip()
    default_max = _coerce_int(
        config.get("max_results"),
        default=_DEFAULT_MAX_RESULTS,
        minimum=1,
        maximum=_MAX_RESULTS_CAP,
    )
    timeout_seconds = _coerce_int(
        config.get("timeout_seconds"),
        default=_DEFAULT_TIMEOUT_SECONDS,
        minimum=1,
        maximum=_MAX_TIMEOUT_SECONDS,
    )
    default_depth = str(config.get("default_search_depth") or "basic").strip().lower()
    if default_depth not in _VALID_TAVILY_DEPTHS:
        logger.log(
            f"web/tavily skill {skill.id}: invalid default_search_depth="
            f"{default_depth!r}; falling back to 'basic'.",
        )
        default_depth = "basic"
    default_topic = str(config.get("default_topic") or "general").strip().lower()
    if default_topic not in _VALID_TAVILY_TOPICS:
        logger.log(
            f"web/tavily skill {skill.id}: invalid default_topic="
            f"{default_topic!r}; falling back to 'general'.",
        )
        default_topic = "general"
    default_include_domains = _parse_csv_list(config.get("include_domains"))
    default_exclude_domains = _parse_csv_list(config.get("exclude_domains"))
    slug = _slug(skill.name or "web")

    async def search(args: dict[str, Any], ctx: ToolContext) -> str:
        query = str(args.get("query") or ctx.user_query or "").strip()
        if not query:
            return json.dumps({"error": "query is required"})
        if not api_key:
            # Tavily authenticates every request — no anonymous tier — so
            # this is a hard configuration error rather than a graceful
            # downgrade. Surface as a tool error JSON so the runner's
            # standard tool-error path picks it up.
            return json.dumps({
                "error": "Tavily api_key is not configured on this web skill",
            })

        max_results = _coerce_int(
            args.get("max_results"),
            default=default_max,
            minimum=1,
            maximum=_MAX_RESULTS_CAP,
        )

        depth_arg = str(args.get("search_depth") or "").strip().lower()
        if depth_arg in _VALID_TAVILY_DEPTHS:
            search_depth = depth_arg
        else:
            if depth_arg:
                logger.log(
                    f"web/tavily: ignoring unknown search_depth={depth_arg!r}",
                )
            search_depth = default_depth

        topic_arg = str(args.get("topic") or "").strip().lower()
        if topic_arg in _VALID_TAVILY_TOPICS:
            topic = topic_arg
        else:
            if topic_arg:
                logger.log(f"web/tavily: ignoring unknown topic={topic_arg!r}")
            topic = default_topic

        include_domains = (
            _parse_csv_list(args.get("include_domains")) or default_include_domains
        )
        exclude_domains = (
            _parse_csv_list(args.get("exclude_domains")) or default_exclude_domains
        )

        body: dict[str, Any] = {
            "query": query,
            "search_depth": search_depth,
            "topic": topic,
            "max_results": max_results,
            # We deliberately leave include_answer / include_raw_content
            # off so the agent's LLM does its own synthesis.
            "include_answer": False,
        }
        if include_domains:
            body["include_domains"] = include_domains
        if exclude_domains:
            body["exclude_domains"] = exclude_domains

        raw_time_range = args.get("time_range")
        if isinstance(raw_time_range, str):
            normalised = raw_time_range.strip().lower()
            if normalised in _VALID_TIME_RANGES:
                body["time_range"] = normalised
            elif normalised:
                logger.log(
                    f"web/tavily: ignoring unknown time_range={raw_time_range!r}",
                )

        headers = {
            "authorization": f"Bearer {api_key}",
            "content-type": "application/json",
            "accept": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await asyncio.wait_for(
                    client.post(_TAVILY_API_URL, json=body, headers=headers),
                    timeout=timeout_seconds,
                )
        except asyncio.TimeoutError:
            return json.dumps({
                "error": f"Tavily request timed out after {timeout_seconds}s",
                "query": query,
            })
        except httpx.HTTPError as exc:
            return json.dumps({
                "error": f"Tavily transport error: {exc}",
                "query": query,
            })

        if resp.status_code >= 400:
            # Tavily returns JSON error bodies most of the time, so we
            # surface the parsed detail when we can; fall back to a text
            # snippet otherwise. Helps the operator chase 401 / 429 / 4xx
            # without us drowning the LLM in HTML.
            try:
                err = resp.json()
                detail = err.get("detail") or err.get("error") or err
            except ValueError:
                detail = (resp.text or "")[:300]
            return json.dumps({
                "error": f"Tavily returned HTTP {resp.status_code}",
                "detail": detail,
                "query": query,
            })

        try:
            data = resp.json()
        except ValueError:
            return json.dumps({
                "error": "Tavily response was not valid JSON",
                "snippet": (resp.text or "")[:300],
                "query": query,
            })

        results = _shape_tavily_results(data, limit=max_results)
        return json.dumps({
            "query": query,
            "result_count": len(results),
            "results": results,
        }, default=str)

    return FunctionTool(
        name=f"web_search__{slug}",
        description=(
            f"Search the live web via Tavily ('{skill.name}'). PREFER THIS "
            "TOOL for any question that needs fresh public-internet "
            "information — current events, recent product releases, news, "
            "or definitions of things that may have changed since model "
            "training. Do NOT use it for the user's private documents (those "
            "go through the rag_*/graph_* retrievers) or for structured "
            "database lookups (use the sql_query__* tool instead). Returns a "
            "ranked list of {title, url, snippet, score} hits."
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Free-text web search query. Be specific — names, "
                        "places, dates, jargon, all help."
                    ),
                },
                "max_results": {
                    "type": "integer",
                    "description": (
                        f"Maximum hits to return, 1-{_MAX_RESULTS_CAP}. "
                        f"Defaults to the skill's configured value ({default_max})."
                    ),
                },
                "search_depth": {
                    "type": "string",
                    "enum": sorted(_VALID_TAVILY_DEPTHS),
                    "description": (
                        "Upgrade to 'advanced' for research-heavy questions "
                        f"that need more per-hit context. Default: {default_depth}. "
                        "'advanced' costs roughly 2x credits."
                    ),
                },
                "topic": {
                    "type": "string",
                    "enum": sorted(_VALID_TAVILY_TOPICS),
                    "description": (
                        "Bias ranking toward this content type. Default: "
                        f"{default_topic}. 'news' pairs well with the "
                        "time_range arg for time-sensitive queries."
                    ),
                },
                "time_range": {
                    "type": "string",
                    "enum": sorted(_VALID_TIME_RANGES),
                    "description": (
                        "Optional freshness filter. Omit for all-time "
                        "results; set when the question is explicitly "
                        "time-sensitive."
                    ),
                },
                "include_domains": {
                    "type": "string",
                    "description": (
                        "Comma-separated hostnames to restrict the search "
                        "to, e.g. 'wikipedia.org,arxiv.org'. Overrides the "
                        f"skill default ({', '.join(default_include_domains) or 'none'})."
                    ),
                },
                "exclude_domains": {
                    "type": "string",
                    "description": (
                        "Comma-separated hostnames to drop from results, "
                        "e.g. 'pinterest.com'. Overrides the skill default "
                        f"({', '.join(default_exclude_domains) or 'none'})."
                    ),
                },
            },
            "required": ["query"],
        },
        fn=search,
    )


def _shape_tavily_results(
    payload: dict[str, Any], *, limit: int,
) -> list[dict[str, Any]]:
    """Convert Tavily's response JSON into the flat hit-list shape the
    agent's LLM expects. Tavily's ``results`` carries title/url/content/
    score per hit; we forward those plus ``published_date`` when the
    topic was ``news`` (Tavily includes it only in that mode)."""
    raw = payload.get("results")
    if not isinstance(raw, list):
        return []
    shaped: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("url") or "").strip()
        title = str(entry.get("title") or "").strip()
        snippet = str(entry.get("content") or "").strip()
        if not url and not title:
            continue
        shaped.append({
            "title": title or None,
            "url": url or None,
            "snippet": snippet or None,
            "score": entry.get("score"),
            "published_date": entry.get("published_date"),
        })
        if len(shaped) >= limit:
            break
    return shaped
