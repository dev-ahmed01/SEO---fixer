import httpx
import pytest

from seo_fixer.crawler import CrawlConfig, Crawler


@pytest.mark.asyncio
async def test_wordpress_sitemap_index_seeds_discovered_pages_safely():
    calls = []
    index = """<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.com/wp-sitemap-posts-post-1.xml</loc></sitemap>
      <sitemap><loc>https://outside.example/harmful.xml</loc></sitemap>
    </sitemapindex>"""
    urls = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://example.com/posts/one</loc></url>
      <url><loc>https://example.com/posts/two</loc></url>
      <url><loc>https://example.com/admin/secret</loc></url>
      <url><loc>https://external.example/</loc></url>
    </urlset>"""
    def handler(request):
        calls.append(request.url.path)
        path = request.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /posts/two")
        if path == "/wp-sitemap.xml":
            return httpx.Response(200, text=index)
        if path == "/wp-sitemap-posts-post-1.xml":
            return httpx.Response(200, text=urls)
        if path == "/sitemap.xml":
            return httpx.Response(404)
        return httpx.Response(200, text="<html><head><title>Post</title></head><body><h1>Post</h1></body></html>",
                              headers={"content-type": "text/html"})
    cfg = CrawlConfig("https://example.com/", sitemap_mode="wordpress",
                      max_pages=5, max_depth=0, delay=0, allow_private=True)
    result = await Crawler(cfg, httpx.MockTransport(handler)).crawl()
    assert "https://example.com/posts/one" in {p.url for p in result.pages}
    assert "https://example.com/posts/two" in {p.url for p in result.pages}
    assert next(p for p in result.pages if p.url.endswith("/two")).error == "blocked_by_robots"
    assert "/posts/two" not in calls
    assert "/admin/secret" not in calls
    assert "/harmful.xml" not in calls


@pytest.mark.asyncio
async def test_malformed_sitemap_falls_back_to_link_crawl():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/sitemap.xml":
            return httpx.Response(200, text="<not-valid")
        if request.url.path == "/":
            return httpx.Response(200, text='<html><a href="/a">A</a></html>',
                                  headers={"content-type": "text/html"})
        return httpx.Response(200, text="<html><h1>A</h1></html>",
                              headers={"content-type": "text/html"})
    audit = await Crawler(CrawlConfig("https://example.com/", sitemap_mode="generic",
                      max_pages=3, delay=0, allow_private=True),
                      httpx.MockTransport(handler)).crawl()
    assert {p.url for p in audit.pages} == {
        "https://example.com/", "https://example.com/a"
    }


def test_sitemap_mode_rejects_unsupported_types():
    with pytest.raises(ValueError, match="sitemap_mode"):
        CrawlConfig("https://example.com/", sitemap_mode="unrestricted")
