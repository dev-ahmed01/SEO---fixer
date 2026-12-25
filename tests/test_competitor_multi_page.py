import httpx
import pytest

from seo_fixer.competitors import Result, compare_competitors
from seo_fixer.content import analyze_audit
from seo_fixer.core import Audit, extract_html


@pytest.mark.asyncio
async def test_serp_sample_is_reused_for_two_target_pages():
    p1 = extract_html("https://example.com/a",
                      "<html><main><h1>Coworking</h1><p>Flexible desks.</p></main></html>")
    p2 = extract_html("https://example.com/b",
                      "<html><main><h1>Coworking</h1><p>Shared working desks.</p></main></html>")
    audit = Audit("https://example.com/", [p1, p2])
    analyze_audit(audit, {p1.url: ["coworking"], p2.url: ["coworking"]})
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=(
            "<html><main><h1>Coworking comparison</h1>"
            "<h2>Price and features</h2>"
            "<p>Dedicated desk rentals and monthly contracts with meeting rooms.</p>"
            "</main></html>"
        ), headers={"content-type": "text/html"})

    output = await compare_competitors(audit, [
        Result("coworking", "https://competitor.example/a", 1),
        Result("coworking", "https://competitor.example/b", 2),
    ], delay=0, allow_private=True, transport=httpx.MockTransport(handler))
    assert len(output) == 2
    assert all(item["sample_size"] == 2 for item in output)
    assert paths.count("/a") == 1
    assert paths.count("/b") == 1
    assert len(p1.content["competitor_gaps"]) == 1
    assert len(p2.content["competitor_gaps"]) == 1
