import csv
import httpx
import pytest

from seo_fixer.competitors import (
    Result, compare_competitors, legacy_google_results, read_serp_csv
)
from seo_fixer.content import analyze_audit
from seo_fixer.core import Audit, extract_html
from seo_fixer.report import export


def test_serp_csv_parsing_and_validation(tmp_path):
    path = tmp_path / "results.csv"
    path.write_text(
        "keyword,url,rank\ncoworking,https://competitor.example/article,1\n",
        encoding="utf-8"
    )
    assert read_serp_csv(path) == [
        Result("coworking", "https://competitor.example/article", 1)
    ]
    path.write_text("keyword,url,rank\ncoworking,file:///etc/passwd,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid"):
        read_serp_csv(path)


@pytest.mark.asyncio
async def test_compare_respects_robots_skips_disallowed_competitor():
    site = extract_html(
        "https://example.com/",
        "<html><body><main><h1>Coworking</h1><p>Flexible coworking offices.</p></main></body></html>"
    )
    audit = Audit(site.url, [site])
    analyze_audit(audit, {site.url: ["coworking"]})
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private")
        if req.url.path == "/private":
            pytest.fail("Disallowed page was fetched")
        return httpx.Response(404)

    output = await compare_competitors(
        audit, [Result("coworking", "https://competitor.example/private", 1)],
        delay=0, allow_private=True, transport=httpx.MockTransport(handler)
    )
    assert output[0]["sample_size"] == 0
    assert calls == ["/robots.txt"]


@pytest.mark.asyncio
async def test_comparison_populates_directional_gaps_and_csv(tmp_path):
    site = extract_html(
        "https://example.com/",
        '<html><main><h1>Coworking</h1><p>Coworking desks for growing teams.</p></main></html>'
    )
    audit = Audit(site.url, [site])
    analyze_audit(audit, {site.url: ["coworking"]})
    competitor_html = (
        "<html><main><h1>Coworking</h1><h2>Features</h2>"
        "<p>Coworking accessible pricing memberships utilities transport "
        "location meeting spaces events collaboration flexibility community.</p>"
        "</main></html>"
    )
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=competitor_html,
                              headers={"content-type": "text/html"})

    comps = await compare_competitors(
        audit, [Result("coworking", "https://competitor.example/guide", 1)],
        delay=0, allow_private=True, transport=httpx.MockTransport(handler)
    )
    assert comps[0]["sample_size"] == 1
    assert "median_competitor_words" in comps[0]
    assert audit.pages[0].content["competitor_gaps"][0]["compared_pages"] == 1
    summary = export(audit, detect_for_test(audit), tmp_path, comparisons=comps)
    assert summary["content_pages"] == 1
    assert (tmp_path / "content.csv").exists()
    assert (tmp_path / "competitor_gaps.csv").exists()
    assert "Content quality overview" in (tmp_path / "report.md").read_text()


def detect_for_test(audit):
    from seo_fixer.detectors import detect
    return detect(audit)


@pytest.mark.asyncio
async def test_legacy_google_provider_mocked_no_credentials_in_error():
    def handler(req):
        assert req.url.params["q"] == "coworking"
        assert req.url.params["cx"] == "search_id"
        return httpx.Response(200, json={
            "items": [{"link": "https://competitor.example/a"}]
        })
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        items = await legacy_google_results(["coworking"], "SECRET_KEY", "search_id", client)
        assert items[0].source == "legacy_google"
        assert items[0].rank == 1

    async with httpx.AsyncClient(transport=httpx.MockTransport(
        lambda req: httpx.Response(403)
    )) as client:
        with pytest.raises(ValueError) as exc:
            await legacy_google_results(["coworking"], "SECRET_KEY", "search_id", client)
        assert "SECRET_KEY" not in str(exc.value)
