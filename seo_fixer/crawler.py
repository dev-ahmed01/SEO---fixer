"""Bounded async crawler: robots, redirects, crawling, optional rendering, links."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from time import monotonic
from urllib.parse import urlsplit
from typing import Any

import httpx

from .core import Audit, Page, crawlable_path, extract_html, normalize_url, same_host, validate_target
from .robots import RobotsPolicy

USER_AGENT = "SEO-Fixer/0.4 (+https://github.com/dev-ahmed01/SEO---fixer)"

logger = logging.getLogger("seo_fixer.crawler")


@dataclass
class CrawlConfig:
    start_url: str
    max_pages: int = 100
    max_depth: int = 3
    concurrency: int = 3
    delay: float = 1.0
    timeout: float = 15.0
    user_agent: str = USER_AGENT
    render_js: bool = False
    check_external: bool = False
    external_limit: int = 50
    allow_private: bool = False
    priority_scores: dict[str, float] | None = None
    sitemap_mode: str = "none"

    def __post_init__(self) -> None:
        self.start_url = normalize_url(self.start_url)
        if self.sitemap_mode not in {"none", "generic", "wordpress"}:
            raise ValueError("sitemap_mode must be none, generic or wordpress")
        if not 1 <= self.max_pages <= 100_000:
            raise ValueError("max_pages must be between 1 and 100000")
        if not 0 <= self.max_depth <= 50:
            raise ValueError("max_depth must be between 0 and 50")
        if not 1 <= self.concurrency <= 20:
            raise ValueError("concurrency must be between 1 and 20")
        if not 0 <= self.delay <= 120 or not 1 <= self.timeout <= 120:
            raise ValueError("Invalid timeout or delay")
        if not 0 <= self.external_limit <= 5000:
            raise ValueError("external_limit must be between 0 and 5000")


class Renderer:
    """Browser rendering is opt-in; routes reject private destinations."""
    def __init__(self, allow_private: bool, timeout: float):
        self.allow_private = allow_private
        self.timeout = timeout

    async def __aenter__(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise RuntimeError("Install browser support: pip install 'seo-fixer[browser]'") from exc
        self.playwright = await async_playwright().start()
        try:
            self.browser = await self.playwright.chromium.launch(headless=True)
        except Exception:
            await self.playwright.stop()
            raise
        return self

    async def __aexit__(self, *_):
        await self.browser.close()
        await self.playwright.stop()

    async def render(self, url: str) -> str:
        page = await self.browser.new_page()
        async def guard(route: Any) -> None:
            try:
                await asyncio.to_thread(validate_target, route.request.url, self.allow_private)
                await route.continue_()
            except (ValueError, OSError):
                await route.abort()
        try:
            await page.route("**/*", guard)
            await page.goto(url, wait_until="domcontentloaded", timeout=int(self.timeout * 1000))
            await page.wait_for_timeout(400)
            return await page.content()
        finally:
            await page.close()


class Crawler:
    def __init__(self, config: CrawlConfig, transport: httpx.AsyncBaseTransport | None = None):
        self.config = config
        self.transport = transport
        self._last_request: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.policy = RobotsPolicy()

    async def _pace(self, url: str, delay: float) -> None:
        host = urlsplit(url).netloc
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            wait = self._last_request.get(host, 0) + delay - monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request[host] = monotonic()

    async def _fetch(self, url: str, *, method: str = "GET", in_scope: bool = True,
                     robots_delay: float = 0, respect_robots: bool = True
                     ) -> tuple[str, int, str, dict[str, str], int, int, list[dict[str, object]]]:
        started = monotonic()
        current = url
        chain: list[dict[str, object]] = []
        for redirects in range(6):
            validate_target(current, self.config.allow_private)
            if in_scope and not same_host(current, self.config.start_url):
                raise ValueError("Redirect left the allowed hostname")
            if respect_robots and not self.policy.allowed(current, self.config.user_agent):
                raise ValueError('Disallowed redirect target by robots.txt')
            await self._pace(current, max(self.config.delay, robots_delay))
            async with self.client.stream(method, current, follow_redirects=False) as response:
                if response.status_code in {301, 302, 303, 307, 308} and response.headers.get("location"):
                    chain.append({
                        "url": current, "status": response.status_code,
                        "location": response.headers["location"][:2048],
                    })
                    current = normalize_url(response.headers["location"], current)
                    continue
                content = bytearray()
                if method != "HEAD":
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > 2_000_000:
                            raise ValueError("Response exceeded the 2MB limit")
                headers = {k.lower(): v for k, v in response.headers.items()}
                encoding = response.encoding or "utf-8"
                body = content.decode(encoding, errors="replace")
                elapsed_ms = round((monotonic() - started) * 1000)
                chain.append({"url": current, "status": response.status_code})
                return current, response.status_code, body, headers, redirects, elapsed_ms, chain
        raise ValueError("Too many redirects")

    async def _robots(self) -> RobotsPolicy:
        parsed = urlsplit(self.config.start_url)
        url = parsed.scheme + "://" + parsed.netloc + "/robots.txt"
        try:
            _, status, body, _, _, _, _ = await self._fetch(url, respect_robots=False)
        except (httpx.HTTPError, ValueError, OSError):
            return RobotsPolicy(default_allow=False)
        if status == 200:
            return RobotsPolicy.parse(body)
        # Fail closed for non-404 responses, including 403 and transient 5xx.
        return RobotsPolicy(default_allow=status in {404, 410})

    async def _sitemap_urls(self) -> list[str]:
        """Read a small robots-aware XML sitemap sample from the same hostname.

        Does not bypass scope, page caps, response size, or crawl-delay limits.
        """
        from defusedxml import ElementTree
        base = self.config.start_url
        parsed = urlsplit(base)
        origin = parsed.scheme + "://" + parsed.netloc
        filenames = (
            ["/wp-sitemap.xml", "/sitemap.xml"]
            if self.config.sitemap_mode == "wordpress" else ["/sitemap.xml"]
        )
        pending = [(origin + path, 0) for path in filenames]
        checked: set[str] = set()
        discovered: list[str] = []
        while pending and len(checked) < 8 and len(discovered) < self.config.max_pages:
            url, depth = pending.pop(0)
            if url in checked or not same_host(url, base):
                continue
            checked.add(url)
            if not self.policy.allowed(url, self.config.user_agent):
                continue
            try:
                _, status, body, _, _, _, _ = await self._fetch(
                    url, robots_delay=self.policy.delay(self.config.user_agent)
                )
                if status != 200 or len(body) > 2_000_000:
                    continue
                root = ElementTree.fromstring(body)
            except (ValueError, OSError, httpx.HTTPError, ElementTree.ParseError):
                continue
            kind = root.tag.split("}")[-1].lower()
            for tag in root.iter():
                if tag.tag.split("}")[-1].lower() != "loc" or not tag.text:
                    continue
                try:
                    item = normalize_url(tag.text.strip())
                except ValueError:
                    continue
                if not same_host(item, base):
                    continue
                if kind == "sitemapindex" and depth < 2 and len(pending) < 12:
                    if item not in checked:
                        pending.append((item, depth + 1))
                elif kind == "urlset" and crawlable_path(item):
                    if item not in discovered:
                        discovered.append(item)
                    if len(discovered) >= self.config.max_pages:
                        break
        return discovered

    async def crawl(self) -> Audit:
        validate_target(self.config.start_url, self.config.allow_private)
        config = self.config
        audit = Audit(config.start_url)
        stats = audit.stats
        seen: set[str] = set()
        queue: asyncio.PriorityQueue[tuple[float, int, tuple[str, int] | None]] = asyncio.PriorityQueue()
        sequence = 0
        self.client = httpx.AsyncClient(
            timeout=config.timeout, headers={"User-Agent": config.user_agent},
            transport=self.transport, trust_env=False,
            limits=httpx.Limits(max_connections=max(4, config.concurrency * 2))
        )
        logger.info("crawl_start", extra={"event": "crawl_start",
                                          "start_url": config.start_url,
                                          "max_pages": config.max_pages,
                                          "concurrency": config.concurrency,
                                          "render_js": config.render_js})
        async with self.client:
            self.policy = await self._robots()
            async def enqueue(url: str, depth: int) -> None:
                nonlocal sequence
                if depth > config.max_depth or len(seen) >= config.max_pages:
                    return
                if url in seen or not same_host(url, config.start_url) or not crawlable_path(url):
                    return
                seen.add(url)
                sequence += 1
                stats.requested += 1
                # Higher precomputed score wins among already discovered URLs.
                # A later crawl must still discover a URL before it can be prioritized.
                priority = -(config.priority_scores or {}).get(url, 0.0)
                await queue.put((priority, sequence, (url, depth)))

            await enqueue(config.start_url, 0)
            if config.sitemap_mode != "none" and self.policy.default_allow:
                for sitemap_url in await self._sitemap_urls():
                    await enqueue(sitemap_url, 0)

            async def worker(renderer: Renderer | None) -> None:
                while True:
                    _, _, entry = await queue.get()
                    try:
                        if entry is None:
                            return
                        url, depth = entry
                        if not self.policy.allowed(url, config.user_agent):
                            audit.pages.append(Page(url=url, error="blocked_by_robots"))
                            stats.record_error("blocked_by_robots")
                            logger.debug("page_blocked", extra={"event": "page_blocked",
                                                                 "url": url})
                            continue
                        try:
                            final, status, body, headers, redirects, elapsed, chain = await self._fetch(
                                url, robots_delay=self.policy.delay(config.user_agent)
                            )
                            stats.record_response(
                                status, elapsed, redirects=redirects,
                                size=len(body.encode("utf-8", "replace")),
                            )
                            if status >= 400 or "html" not in headers.get("content-type", "text/html").lower():
                                page = Page(url=url, final_url=final, status=status,
                                            content_type=headers.get("content-type", ""),
                                            redirects=redirects, redirect_chain=chain,
                                            elapsed_ms=elapsed)
                                audit.pages.append(page)
                                continue
                            render_error = ""
                            if renderer is not None:
                                try:
                                    body = await renderer.render(final)
                                except Exception as exc:
                                    render_error = type(exc).__name__ + ": " + str(exc)[:160]
                            page = extract_html(final, body, status, headers, redirects,
                                                 elapsed, redirect_chain=chain)
                            page.url = url
                            page.final_url = final
                            page.render_error = render_error
                            audit.pages.append(page)
                            logger.debug("page_ok", extra={"event": "page_ok",
                                                            "url": url, "final_url": final,
                                                            "status": status, "elapsed_ms": elapsed,
                                                            "redirects": redirects})
                            for link in page.links:
                                await enqueue(link.url, depth + 1)
                        except (httpx.HTTPError, ValueError, OSError) as exc:
                            label = "blocked_by_robots" if "Disallowed redirect target" in str(exc) else type(exc).__name__
                            audit.pages.append(Page(url=url, error=label if label == "blocked_by_robots" else label + ": " + str(exc)[:160]))
                            stats.record_error(label)
                            logger.info("page_error", extra={"event": "page_error",
                                                              "url": url, "error": label})
                    finally:
                        queue.task_done()

            async def run_workers(renderer: Renderer | None) -> None:
                workers = [asyncio.create_task(worker(renderer)) for _ in range(config.concurrency)]
                try:
                    await queue.join()
                finally:
                    for _ in workers:
                        nonlocal_sequence_marker = len(seen) + len(workers) + queue.qsize()
                        await queue.put((float("inf"), nonlocal_sequence_marker, None))
                    await asyncio.gather(*workers)

            if config.render_js:
                async with Renderer(config.allow_private, config.timeout) as renderer:
                    await run_workers(renderer)
            else:
                await run_workers(None)
            audit.pages.sort(key=lambda p: p.url)
            if config.check_external:
                outgoing = sorted({
                    link.url for page in audit.pages for link in page.links
                    if not same_host(link.url, config.start_url)
                })[:config.external_limit]
                sem = asyncio.Semaphore(4)
                async def inspect(url: str) -> None:
                    async with sem:
                        try:
                            _, status, _, _, _, _, _ = await self._fetch(url, method="HEAD", in_scope=False, respect_robots=False)
                            if status in {404, 405, 410, 501}:
                                _, status, _, _, _, _, _ = await self._fetch(url, in_scope=False, respect_robots=False)
                            audit.external_status[url] = status
                        except (httpx.HTTPError, ValueError, OSError):
                            audit.external_status[url] = 0
                await asyncio.gather(*(inspect(url) for url in outgoing))
        logger.info("crawl_done", extra={"event": "crawl_done", **audit.stats.summary()})
        return audit
