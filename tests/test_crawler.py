import httpx
import pytest

from seo_fixer.crawler import CrawlConfig, Crawler
from seo_fixer.detectors import RULES, detect
from seo_fixer.report import export


@pytest.mark.asyncio
async def test_crawl_respects_robots_and_finds_sitewide_duplicates(tmp_path):
    html = """
    <html><head><title>Same title across example test pages</title>
    <meta name="description" content="Same description" />
    <link rel="canonical" href="/" /></head>
    <body><h1>Example</h1><a href="/two">Two</a>
    <a href="/blocked">Blocked</a><a href="/missing">Missing</a></body></html>
    """
    calls = []
    def handler(request):
        calls.append(request.url.path)
        routes = {
            "/robots.txt": (200, "User-agent: *\nDisallow: /blocked"),
            "/": (200, html),
            "/two": (200, html),
            "/missing": (404, "Not Found"),
        }
        status, body = routes.get(request.url.path, (500, "Unexpected"))
        return httpx.Response(status, text=body, headers={"content-type": "text/html"})

    config = CrawlConfig("https://example.com/", max_pages=10, delay=0, allow_private=True)
    audit = await Crawler(config, httpx.MockTransport(handler)).crawl()
    assert len(audit.pages) == 4
    assert "/blocked" not in calls
    assert any(p.error == "blocked_by_robots" for p in audit.pages)
    issues = detect(audit)
    codes = {i.code for i in issues}
    assert {"robots_blocked", "http_error", "duplicate_title", "broken_internal_link"} <= codes
    assert len(RULES) >= 20
    summary = export(audit, issues, tmp_path)
    assert summary["total_pages"] == 4
    assert (tmp_path / "report.md").exists()
    assert (tmp_path / "pages.csv").exists()
    assert (tmp_path / "issues.csv").exists()
    assert (tmp_path / "summary.json").exists()


@pytest.mark.asyncio
async def test_robots_unavailable_fails_closed():
    def handler(request):
        return httpx.Response(503, text="Unavailable")
    audit = await Crawler(
        CrawlConfig("https://example.com", delay=0, allow_private=True),
        httpx.MockTransport(handler)
    ).crawl()
    assert len(audit.pages) == 1
    assert audit.pages[0].error == "blocked_by_robots"


def test_detector_selection_rejects_unknown():
    from seo_fixer.core import Audit
    with pytest.raises(ValueError, match="Unknown detectors"):
        detect(Audit("https://example.com/"), {"does_not_exist"})


@pytest.mark.asyncio
async def test_redirect_into_robots_disallow_is_not_fetched():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /blocked")
        if request.url.path == "/":
            return httpx.Response(302, headers={"location": "/blocked"})
        raise AssertionError("Redirect destination must not be requested")

    audit = await Crawler(
        CrawlConfig("https://example.com/", delay=0, allow_private=True),
        httpx.MockTransport(handler)
    ).crawl()
    assert audit.pages[0].error == "blocked_by_robots"
    assert calls == ["/robots.txt", "/"]


@pytest.mark.asyncio
async def test_external_broken_link_is_opt_in():
    def handler(request):
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "example.com":
            return httpx.Response(
                200, text='<html><a href="https://other.example/missing">External</a></html>',
                headers={"content-type": "text/html"}
            )
        return httpx.Response(404)

    config = CrawlConfig("https://example.com/", delay=0, allow_private=True,
                         check_external=True, external_limit=2)
    audit = await Crawler(config, httpx.MockTransport(handler)).crawl()
    assert audit.external_status["https://other.example/missing"] == 404
    assert "broken_external_link" in {i.code for i in detect(audit)}


def test_non200_status_has_a_detector():
    from seo_fixer.core import Audit, Page
    audit = Audit("https://example.com/", pages=[
        Page(url="https://example.com/", status=204, content_type="text/html")
    ])
    assert "unexpected_status" in {i.code for i in detect(audit)}
