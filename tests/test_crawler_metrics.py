"""Crawl-time instrumentation: redirect chain, CrawlStats, structured logging."""
from __future__ import annotations

import logging

import httpx
import pytest

from seo_fixer.crawler import CrawlConfig, Crawler


def _ok_html(body: str = "<p>ok</p>") -> str:
    return f"<html><head><title>Hi</title></head><body>{body}</body></html>"


def _text_response(status: int, body: str, content_type: str = "text/html") -> httpx.Response:
    return httpx.Response(status, text=body, headers={"content-type": content_type})


@pytest.mark.asyncio
async def test_redirect_chain_is_preserved_on_each_page():
    def handler(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404)
        if path == "/":
            return httpx.Response(301, headers={"location": "/landing"})
        if path == "/landing":
            return httpx.Response(302, headers={"location": "/final"})
        if path == "/final":
            return _text_response(200, _ok_html())
        raise AssertionError("Unexpected path " + path)

    config = CrawlConfig("https://example.com/", delay=0, allow_private=True, max_pages=5)
    audit = await Crawler(config, httpx.MockTransport(handler)).crawl()
    assert audit.pages[0].redirects == 2
    chain = audit.pages[0].redirect_chain
    assert [hop["url"] for hop in chain] == [
        "https://example.com/",
        "https://example.com/landing",
        "https://example.com/final",
    ]
    assert chain[0]["status"] == 301
    assert chain[1]["status"] == 302
    assert chain[2]["status"] == 200


@pytest.mark.asyncio
async def test_stats_track_success_failure_and_status_counts():
    def handler(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404)
        if path == "/":
            return _text_response(200, _ok_html('<a href="/missing">m</a><a href="/ok">o</a>'))
        if path == "/ok":
            return _text_response(200, _ok_html())
        if path == "/missing":
            return _text_response(404, "nope")
        raise AssertionError(path)

    config = CrawlConfig("https://example.com/", delay=0, allow_private=True, max_pages=5)
    audit = await Crawler(config, httpx.MockTransport(handler)).crawl()
    summary = audit.stats.summary()
    assert summary["fetched"] == 3
    assert summary["successful"] == 2
    assert summary["failed"] == 1
    assert summary["status_counts"][200] == 2
    assert summary["status_counts"][404] == 1
    assert summary["bytes_total"] > 0
    assert summary["avg_fetch_ms"] >= 0


@pytest.mark.asyncio
async def test_crawl_start_and_done_are_logged(caplog):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _text_response(200, _ok_html())

    config = CrawlConfig("https://example.com/", delay=0, allow_private=True, max_pages=1)
    with caplog.at_level(logging.INFO, logger="seo_fixer.crawler"):
        await Crawler(config, httpx.MockTransport(handler)).crawl()
    events = [getattr(r, "event", None) for r in caplog.records]
    assert "crawl_start" in events
    assert "crawl_done" in events


@pytest.mark.asyncio
async def test_blocked_by_robots_is_counted_in_stats():
    def handler(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /blocked")
        if path == "/":
            return _text_response(200, _ok_html('<a href="/blocked">b</a>'))
        raise AssertionError(path)

    config = CrawlConfig("https://example.com/", delay=0, allow_private=True, max_pages=5)
    audit = await Crawler(config, httpx.MockTransport(handler)).crawl()
    assert audit.stats.blocked_by_robots == 1
    assert audit.stats.error_counts.get("blocked_by_robots") == 1
