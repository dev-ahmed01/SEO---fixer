"""Direct unit tests for the offline gap detectors added to close catalog gaps.

These complement the corpus/harness coverage with targeted positive and (crucially)
negative cases, so a regression cannot hide behind the corpus labels.
"""
from __future__ import annotations

from seo_fixer.content import analyze_audit
from seo_fixer.core import Audit, extract_html
from seo_fixer.detectors import detect

HOST = "https://unit.example"
VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'


def _page(path, *, title="A perfectly reasonable page title goes here",
          head_extra="", body=None, status=200):
    url = HOST + path
    body = body or "".join(f"<p>{'word ' * 40}</p>" for _ in range(3))
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8">{VIEWPORT}'
            f'<title>{title}</title><meta name="description" '
            f'content="{"d " * 45}"><link rel="canonical" href="{url}">{head_extra}'
            f'</head><body><main><h1>Heading</h1><h2>Sub</h2>{body}</main></body></html>')
    return extract_html(url, html, status=status, headers={"content-type": "text/html"})


def _codes(pages, url):
    audit = Audit(start_url=pages[0].url, pages=pages)
    analyze_audit(audit, {})
    return {i.code for i in detect(audit) if i.url == url}


def test_soft_404_fires_on_notfound_title_but_not_on_normal_page():
    gone = _page("/gone", title="404 error: the page you wanted was not found here")
    normal = _page("/ok")
    assert "soft_404" in _codes([gone, normal], gone.url)
    assert "soft_404" not in _codes([gone, normal], normal.url)


def test_meta_refresh_redirect_detected():
    p = _page("/r", head_extra='<meta http-equiv="refresh" content="0; url=/home">')
    assert "meta_refresh_redirect" in _codes([p], p.url)


def test_multiple_viewport_detected_but_single_is_clean():
    dual = _page("/dv", head_extra='<meta name="viewport" content="width=1024">')
    single = _page("/sv")
    assert "multiple_viewport" in _codes([dual], dual.url)
    assert "multiple_viewport" not in _codes([single], single.url)


def test_hreflang_invalid_code():
    p = _page("/i", head_extra='<link rel="alternate" hreflang="english" href="https://a.example/e">'
                               '<link rel="alternate" hreflang="x-default" href="https://a.example/">')
    codes = _codes([p], p.url)
    assert "hreflang_invalid_code" in codes
    assert "hreflang_missing_x_default" not in codes  # x-default present


def test_hreflang_missing_x_default_needs_two_alternates():
    two = _page("/two", head_extra='<link rel="alternate" hreflang="en" href="https://a.example/en">'
                                   '<link rel="alternate" hreflang="fr" href="https://a.example/fr">')
    one = _page("/one", head_extra='<link rel="alternate" hreflang="en" href="https://a.example/en">')
    assert "hreflang_missing_x_default" in _codes([two], two.url)
    assert "hreflang_missing_x_default" not in _codes([one], one.url)  # single alternate


def test_hreflang_no_return_tag_only_when_target_crawled():
    # Target /b is crawled and does not link back -> fires on /a.
    a = _page("/a", head_extra=f'<link rel="alternate" hreflang="en" href="{HOST}/a">'
                               f'<link rel="alternate" hreflang="fr" href="{HOST}/b">'
                               f'<link rel="alternate" hreflang="x-default" href="{HOST}/a">')
    b = _page("/b")
    assert "hreflang_no_return_tag" in _codes([a, b], a.url)
    # Same page, but the alternate target is NOT crawled -> cannot verify -> silent.
    a_ext = _page("/a2", head_extra=f'<link rel="alternate" hreflang="en" href="{HOST}/a2">'
                                    '<link rel="alternate" hreflang="fr" href="https://uncrawled.example/fr">'
                                    f'<link rel="alternate" hreflang="x-default" href="{HOST}/a2">')
    assert "hreflang_no_return_tag" not in _codes([a_ext], a_ext.url)


def test_trailing_slash_inconsistency_both_variants():
    guide = _page("/guide", body="<p>" + "alpha " * 60 + "</p>")
    guide_slash = _page("/guide/", body="<p>" + "beta " * 60 + "</p>")
    codes_guide = _codes([guide, guide_slash], guide.url)
    codes_slash = _codes([guide, guide_slash], guide_slash.url)
    assert "trailing_slash_inconsistency" in codes_guide
    assert "trailing_slash_inconsistency" in codes_slash
    # A lone page with no slash twin is not flagged.
    lone = _page("/solo")
    assert "trailing_slash_inconsistency" not in _codes([lone], lone.url)
