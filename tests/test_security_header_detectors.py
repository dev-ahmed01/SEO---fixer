"""Direct unit tests for the header/transport-security detectors.

Covers the response-header plumbing on Page and the three detectors, including the
negative cases (headers present) and the host-level scope (HSTS / baseline headers are
judged only on the start page, not repeated per URL).
"""
from __future__ import annotations

from seo_fixer.content import analyze_audit
from seo_fixer.core import Audit, extract_html
from seo_fixer.detectors import detect

CT = "text/html; charset=utf-8"
VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'
SECURE = {
    "strict-transport-security": "max-age=63072000",
    "x-content-type-options": "nosniff",
}


def _page(url, *, headers=None):
    body = "".join(f"<p>{'word ' * 40}</p>" for _ in range(3))
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8">{VIEWPORT}'
            f'<title>A perfectly reasonable page title for testing here</title>'
            f'<meta name="description" content="{"d " * 45}">'
            f'<link rel="canonical" href="{url}"></head>'
            f'<body><main><h1>Heading</h1><h2>Sub</h2>{body}</main></body></html>')
    return extract_html(url, html, status=200, headers={"content-type": CT, **(headers or {})})


def _codes(pages, start=None):
    audit = Audit(start_url=start or pages[0].url, pages=pages)
    analyze_audit(audit, {})
    return {(i.code, i.url) for i in detect(audit)}


def test_extract_html_stores_lowercased_headers():
    p = _page("https://e.example/", headers={"Strict-Transport-Security": "max-age=1"})
    assert p.headers["strict-transport-security"] == "max-age=1"
    assert p.headers["content-type"] == CT


def test_http_not_redirected_to_https():
    http = _page("http://e.example/legacy")
    https = _page("https://e.example/")
    codes = _codes([https, http], start=https.url)
    assert ("http_not_redirected_to_https", http.url) in codes
    assert not any(c == "http_not_redirected_to_https" and u == https.url for c, u in codes)


def test_missing_hsts_fires_without_header_and_is_quiet_with_it():
    bare = _page("https://e.example/")
    assert ("missing_hsts", bare.url) in _codes([bare])
    secured = _page("https://e.example/", headers=SECURE)
    assert "missing_hsts" not in {c for c, _ in _codes([secured])}


def test_missing_security_headers_keys_on_x_content_type_options():
    bare = _page("https://e.example/")
    assert ("missing_security_headers", bare.url) in _codes([bare])
    with_opt = _page("https://e.example/", headers={"x-content-type-options": "nosniff"})
    assert "missing_security_headers" not in {c for c, _ in _codes([with_opt])}


def test_header_checks_are_host_level_start_page_only():
    # Start page is fully secured; an interior HTTPS page carries no headers.
    home = _page("https://e.example/", headers=SECURE)
    interior = _page("https://e.example/deep")
    codes = {c for c, _ in _codes([home, interior], start=home.url)}
    assert "missing_hsts" not in codes
    assert "missing_security_headers" not in codes
