"""JSON-LD syntax diagnostics, not simulated Google rich result eligibility."""
from seo_fixer.core import Audit, extract_html
from seo_fixer.structured_data import extract_jsonld, structured_data_issues


def test_extract_typed_schema_graph_and_preserve_multiple_types():
    html = """<html><head><script type="application/ld+json">
    {"@context":"https://schema.org","@graph":[
       {"@id":"https://example.com/#site","@type":"WebSite","name":"Example"},
       {"@type":["Organization","LocalBusiness"],"name":"Example Ltd"},
       {"@id":"https://example.com/#site"}]}
    </script></head><body><h1>Example</h1></body></html>"""
    page = extract_html("https://example.com/", html)
    assert page.structured_data["scripts"] == 1
    assert page.structured_data["types"] == {
        "LocalBusiness": 1, "Organization": 1, "WebSite": 1,
    }
    assert page.structured_data["diagnostics"] == []
    assert structured_data_issues(Audit(page.url, [page])) == []


def test_malformed_jsonld_and_missing_context_are_independent_findings():
    page = extract_html("https://example.com/", """<html><head>
      <script type="application/ld+json">{bad</script>
      <script type="application/ld+json">{"@type":"Article","headline":"X"}</script>
      <script type="application/ld+json">"not a JSON object"</script>
      </head><body><h1>Test</h1></body></html>""")
    issues = structured_data_issues(Audit(page.url, [page]))
    codes = {i.code for i in issues}
    assert {"jsonld_malformed","jsonld_missing_context","jsonld_invalid_root"} <= codes
    assert all(i.severity in {"medium", "low", "info"} for i in issues)
    only = structured_data_issues(Audit(page.url, [page]), enabled={"jsonld_malformed"})
    assert len(only) == 1 and only[0].code == "jsonld_malformed"


def test_no_jsonld_not_reported_as_error():
    page = extract_html("https://example.com/", "<html><h1>No markup</h1></html>")
    assert page.structured_data["scripts"] == 0
    assert not page.structured_data["diagnostics"]


def test_large_jsonld_is_bounded_and_not_stored():
    html = '<script type="application/ld+json">{"@context":"https://schema.org","data":"' + "x" * 160000 + '"}</script>'
    result = extract_jsonld(html)
    assert "jsonld_oversized" in {x["code"] for x in result["diagnostics"]}
    assert "x" * 500 not in str(result)
