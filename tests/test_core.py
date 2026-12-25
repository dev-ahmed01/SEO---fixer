import pytest

from seo_fixer.core import extract_html, normalize_url, validate_target


def test_normalize_url_removes_trackers_and_fragments():
    actual = normalize_url("https://EXAMPLE.com:443/a?b=1&utm_source=abc&a=2#x")
    assert actual == "https://example.com/a?a=2&b=1"


def test_absolute_url_validation_rejects_non_http():
    with pytest.raises(ValueError):
        normalize_url("javascript:alert(1)")
    with pytest.raises(ValueError):
        normalize_url("https://user:secret@example.com/")


@pytest.mark.parametrize("value", [
    "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data",
    "http://[::1]/", "http://10.0.0.1/", "http://localhost/",
])
def test_private_destination_blocked(value):
    with pytest.raises(ValueError):
        validate_target(value)


def test_local_explicit_opt_in():
    validate_target("http://127.0.0.1/", allow_private=True)


def test_extraction_and_relative_links():
    html = """
    <html lang="en"><head><title>Example descriptive home page title</title>
    <meta name="description" content="A useful example page." />
    <link rel="canonical" href="/" /><meta name="viewport" content="width=device-width" />
    </head><body><h1>Homepage</h1><img src="bad.jpg"/>
    <a href="/next?utm_campaign=ad">Next page</a><a href="/empty"></a></body></html>
    """
    page = extract_html("https://example.com/", html)
    assert page.title == "Example descriptive home page title"
    assert page.canonicals == ["https://example.com/"]
    assert page.links[0].url == "https://example.com/next"
    assert page.images_without_alt == ["bad.jpg"]
    assert page.empty_anchor_urls == ["https://example.com/empty"]


def test_hero_heading_inside_header_is_extracted():
    page = extract_html("https://example.com/", """
    <html><body><header><h1>Primary page headline</h1></header></body></html>
    """)
    assert page.h1 == ["Primary page headline"]
