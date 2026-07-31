"""Depth-limited BFS crawler for the web connector.

Fetches seed URLs and (up to ``max_depth`` levels) the links they lead to,
staying on the seeds' hosts unless ``include_url_patterns`` widens the
scope. Pages render through a shared headless-Chromium instance when
``render_js`` is set; everything else goes through httpx. robots.txt is
honored per host for the duration of a crawl.

The crawler only fetches and discovers; extraction/cleaning stays with the
ingestion fetcher that consumes :class:`CrawledPage` items.
"""

from __future__ import annotations

import asyncio
import fnmatch
from dataclasses import dataclass, field
from typing import AsyncIterator, Callable
from urllib import robotparser
from urllib.parse import urldefrag, urljoin, urlparse

import httpx

from app.core.logger import get_logger

logger = get_logger("RAG/WEB_CRAWLER")

USER_AGENT = "VantageIngest/1.0"

# Event callback mirroring ingestion.fetch_event(step, message, status).
EventHook = Callable[[str, str, str], None]


@dataclass
class CrawlConfig:
    seeds: list[str]
    max_depth: int = 0
    max_pages: int = 200
    render_js: bool = False
    include_url_patterns: list[str] = field(default_factory=list)
    exclude_url_patterns: list[str] = field(default_factory=list)
    concurrency: int = 4
    timeout: float = 30.0
    # HTTP authentication for private sites. A bearer token wins over Basic
    # when both are set; credentials go to every request of the crawl
    # (including robots.txt) — scope the seeds/patterns accordingly.
    username: str = ""
    password: str = ""
    bearer_token: str = ""


@dataclass
class CrawledPage:
    url: str
    final_url: str
    status: int
    content_type: str
    body: bytes
    html: str | None
    depth: int


def _normalize(url: str) -> str:
    return urldefrag(url.strip())[0]


def _extract_links(html: str, base_url: str) -> list[str]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absolute = _normalize(urljoin(base_url, href))
        if urlparse(absolute).scheme in ("http", "https"):
            links.append(absolute)
    return links


class WebCrawler:
    def __init__(self, cfg: CrawlConfig, on_event: EventHook | None = None) -> None:
        self._cfg = cfg
        self._on_event = on_event
        self._seed_hosts = {
            urlparse(_normalize(u)).netloc for u in cfg.seeds if u.strip()
        }
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}
        self._semaphore = asyncio.Semaphore(max(1, cfg.concurrency))
        self._playwright = None
        self._browser = None

    def _event(self, step: str, message: str, status: str = "success") -> None:
        if self._on_event is not None:
            self._on_event(step, message, status)

    # -- authentication --------------------------------------------------------

    def _httpx_auth(self) -> httpx.BasicAuth | None:
        if self._cfg.bearer_token:
            return None  # sent as a header instead
        if self._cfg.username or self._cfg.password:
            return httpx.BasicAuth(self._cfg.username, self._cfg.password)
        return None

    def _auth_headers(self) -> dict[str, str]:
        if self._cfg.bearer_token:
            return {"authorization": f"Bearer {self._cfg.bearer_token}"}
        return {}

    # -- scope ---------------------------------------------------------------

    def _in_scope(self, url: str) -> bool:
        """Seed URLs bypass this; discovered links must pass. With include
        patterns set they define the scope; otherwise same-host as a seed.
        Exclude patterns always win."""
        if any(fnmatch.fnmatch(url, pat) for pat in self._cfg.exclude_url_patterns):
            return False
        if self._cfg.include_url_patterns:
            return any(
                fnmatch.fnmatch(url, pat) for pat in self._cfg.include_url_patterns
            )
        return urlparse(url).netloc in self._seed_hosts

    # -- robots.txt ----------------------------------------------------------

    async def _robots_for(self, http: httpx.AsyncClient, url: str) -> robotparser.RobotFileParser | None:
        parsed = urlparse(url)
        host = parsed.netloc
        if host in self._robots:
            return self._robots[host]
        parser: robotparser.RobotFileParser | None = None
        try:
            resp = await http.get(f"{parsed.scheme}://{host}/robots.txt")
            if resp.status_code == 200:
                parser = robotparser.RobotFileParser()
                parser.parse(resp.text.splitlines())
        except Exception:
            parser = None  # unreachable robots.txt == no restrictions
        self._robots[host] = parser
        return parser

    async def _allowed_by_robots(self, http: httpx.AsyncClient, url: str) -> bool:
        parser = await self._robots_for(http, url)
        return parser is None or parser.can_fetch(USER_AGENT, url)

    # -- fetching ------------------------------------------------------------

    async def _ensure_browser(self):
        if self._browser is None:
            from playwright.async_api import async_playwright

            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(headless=True)
        return self._browser

    async def _close_browser(self) -> None:
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    async def _fetch_static(self, http: httpx.AsyncClient, url: str, depth: int) -> CrawledPage:
        response = await http.get(url)
        response.raise_for_status()
        ctype = (
            response.headers.get("content-type", "").split(";", 1)[0].strip()
            or "text/html"
        )
        html = response.text if "html" in ctype else None
        return CrawledPage(
            url=url,
            final_url=str(response.url),
            status=response.status_code,
            content_type=ctype,
            body=response.content,
            html=html,
            depth=depth,
        )

    async def _fetch_rendered(self, http: httpx.AsyncClient, url: str, depth: int) -> CrawledPage:
        browser = await self._ensure_browser()
        # Mirror the static client's auth: Chromium answers Basic challenges
        # via http_credentials; a bearer token rides along as a header.
        page_opts: dict = {"user_agent": USER_AGENT}
        if self._cfg.bearer_token:
            page_opts["extra_http_headers"] = self._auth_headers()
        elif self._cfg.username or self._cfg.password:
            page_opts["http_credentials"] = {
                "username": self._cfg.username,
                "password": self._cfg.password,
            }
        page = await browser.new_page(**page_opts)
        try:
            response = await page.goto(
                url, wait_until="load", timeout=self._cfg.timeout * 1000
            )
            ctype = ""
            status = 200
            if response is not None:
                status = response.status
                ctype = (
                    (response.headers.get("content-type") or "").split(";", 1)[0].strip()
                )
            if ctype and "html" not in ctype:
                # Binary target (PDF etc.) — the browser can't render it;
                # refetch the bytes plainly.
                return await self._fetch_static(http, url, depth)
            try:
                await page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass  # long-polling SPAs never go idle; take what rendered
            html = await page.content()
            return CrawledPage(
                url=url,
                final_url=page.url,
                status=status,
                content_type="text/html",
                body=html.encode("utf-8"),
                html=html,
                depth=depth,
            )
        finally:
            await page.close()

    async def _fetch(self, http: httpx.AsyncClient, url: str, depth: int) -> CrawledPage | None:
        async with self._semaphore:
            if not await self._allowed_by_robots(http, url):
                logger.log(f"web: robots.txt disallows {url}")
                self._event("filter_excluded", f"Blocked by robots.txt: {url}", "skipped")
                return None
            try:
                if self._cfg.render_js:
                    return await self._fetch_rendered(http, url, depth)
                return await self._fetch_static(http, url, depth)
            except Exception as exc:
                logger.log(f"web: request failed for {url}: {exc}")
                self._event("download", f"Request failed for {url}: {exc}", "error")
                return None

    # -- crawl loop ------------------------------------------------------------

    async def crawl(self) -> AsyncIterator[CrawledPage]:
        visited: set[str] = set()
        frontier: list[tuple[str, int]] = []
        for seed in (_normalize(u) for u in self._cfg.seeds if u.strip()):
            if seed not in visited:
                visited.add(seed)
                frontier.append((seed, 0))

        fetched = 0
        try:
            async with httpx.AsyncClient(
                follow_redirects=True,
                timeout=self._cfg.timeout,
                headers={"user-agent": USER_AGENT, **self._auth_headers()},
                auth=self._httpx_auth(),
            ) as http:
                while frontier and fetched < self._cfg.max_pages:
                    batch = frontier[: self._cfg.max_pages - fetched]
                    frontier = frontier[len(batch):]
                    depths = sorted({d for _, d in batch})
                    self._event(
                        "source_scan",
                        f"Crawling {len(batch)} page(s) at depth {depths[0]}"
                        + (f"–{depths[-1]}" if len(depths) > 1 else ""),
                    )
                    pages = await asyncio.gather(
                        *(self._fetch(http, url, d) for url, d in batch)
                    )
                    for page in pages:
                        if page is None:
                            continue
                        fetched += 1
                        if page.html and page.depth < self._cfg.max_depth:
                            for link in _extract_links(page.html, page.final_url):
                                if link not in visited and self._in_scope(link):
                                    visited.add(link)
                                    frontier.append((link, page.depth + 1))
                        yield page
        finally:
            await self._close_browser()
