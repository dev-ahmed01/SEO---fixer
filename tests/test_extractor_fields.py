"""Coverage for the enriched on-page extractor fields.

Each test is deterministic: it drives ``extract_html`` with a tiny hand-written
HTML string so the assertions stay stable across runs and do not reach the
network. The fields under test are all additive on top of the existing
``Page`` dataclass; the previous ``test_crawler.py`` suite exercises the crawler
end-to-end and still passes unchanged.
"""
from __future__ import annotations

import hashlib

from seo_fixer.core import extract_html, _parse_robots_directives


def test_robots_directives_are_parsed_structurally():
    directives = _parse_robots_directives("noindex, Nofollow, max-snippet:140, bogus")
    assert directives["noindex"] is True
    assert directives["nofollow"] is True
    assert directives["max-snippet"] == "140"
    assert "bogus" not in directives


def test_robots_none_implies_noindex_and_nofollow():
    directives = _parse_robots_directives("none")
    assert directives == {"noindex": True, "nofollow": True, "none": True}


def test_pagination_next_prev_are_normalized():
    html = """
    <html><head>
      <link rel="prev" href="/page/1" />
      <link rel="next" href="/page/3" />
    </head><body><p>Hi</p></body></html>
    """
    page = extract_html("https://example.com/page/2", html)
    assert page.pagination == {
        "prev": "https://example.com/page/1",
        "next": "https://example.com/page/3",
    }


def test_image_details_capture_alt_title_dimensions_and_loading():
    html = """
    <html><body>
      <img src="/a.png" alt="A" title="first" width="12" height="8" loading="lazy">
      <img src="/b.png">
    </body></html>
    """
    page = extract_html("https://example.com/", html)
    assert page.images_count == 2
    # Missing alt is still exposed via the existing field.
    assert page.images_without_alt == ["/b.png"]
    first = page.image_details[0]
    assert first.src == "/a.png"
    assert first.alt == "A"
    assert first.title == "first"
    assert first.width == "12" and first.height == "8"
    assert first.loading == "lazy"
    # The second image has no alt attribute; alt is None (distinct from empty).
    assert page.image_details[1].alt is None


def test_link_rel_target_and_nofollow_are_captured():
    html = """
    <html><body>
      <a href="/one" rel="nofollow" target="_blank">one</a>
      <a href="/two">two</a>
    </body></html>
    """
    page = extract_html("https://example.com/", html)
    assert len(page.links) == 2
    one = page.links[0]
    assert one.rel == ["nofollow"]
    assert one.target == "_blank"
    assert one.nofollow is True
    two = page.links[1]
    assert two.rel == []
    assert two.nofollow is False


def test_inline_css_and_javascript_bytes_sum_payload_only():
    style_payload = "body { color: red; }"
    js_payload = "console.log('hi')"
    json_ld = '{"@context": "https://schema.org"}'
    html = (
        "<html><head>"
        f"<style>{style_payload}</style>"
        f"<script>{js_payload}</script>"
        f'<script type="application/ld+json">{json_ld}</script>'
        '<script src="/skip.js">ignored</script>'
        "</head><body></body></html>"
    )
    page = extract_html("https://example.com/", html)
    assert page.inline_css_bytes == len(style_payload.encode("utf-8"))
    # Inline-executed JS only — JSON-LD and external scripts are excluded.
    assert page.inline_js_bytes == len(js_payload.encode("utf-8"))


def test_content_hash_is_sha256_of_raw_html():
    html = "<html><body><p>fixed</p></body></html>"
    page = extract_html("https://example.com/", html)
    assert page.content_hash == hashlib.sha256(html.encode("utf-8")).hexdigest()


def test_microdata_itemtypes_are_collected_without_fetching():
    html = """
    <html><body>
      <div itemscope itemtype="https://schema.org/Article">
        <span itemscope itemtype="https://schema.org/Person"></span>
      </div>
    </body></html>
    """
    page = extract_html("https://example.com/", html)
    assert "https://schema.org/Article" in page.microdata_types
    assert "https://schema.org/Person" in page.microdata_types


def test_malformed_html_does_not_crash_the_extractor():
    # Unclosed tags, missing head, broken attributes.
    html = "<html><body><img alt=  <a href='/x'>x<p>unclosed"
    page = extract_html("https://example.com/", html)
    assert page.content_hash  # extractor returned a page
    assert page.images_count >= 1


def test_x_robots_tag_header_feeds_structured_directives():
    page = extract_html(
        "https://example.com/", "<html><body></body></html>",
        headers={"x-robots-tag": "noindex, nofollow"},
    )
    assert page.robots_directives["noindex"] is True
    assert page.robots_directives["nofollow"] is True
