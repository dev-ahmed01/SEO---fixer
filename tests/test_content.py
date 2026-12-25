from seo_fixer.content import analyze_audit
from seo_fixer.core import Audit, extract_html
from seo_fixer.detectors import detect


def page(url: str, body: str):
    html = f"""<html><head><title>Office Space Guide</title></head><body>
    <main><h1>Office Space</h1><h3>First section</h3>
    <p>{body}</p><ul><li>Details</li></ul><table><tr><td>Rates</td></tr></table>
    </main><script>privateScriptWordsMustNotBeCounted</script></body></html>"""
    return extract_html(url, html)


def test_content_extraction_structure_and_no_scripts():
    p = page("https://example.com/", "Useful office planning content.")
    assert p.headings == [
        {"level": 1, "text": "Office Space"},
        {"level": 3, "text": "First section"}
    ]
    assert p.elements["tables"] == 1
    assert p.elements["lists"] == 1
    assert p.paragraphs == ["Useful office planning content."]
    assert "privateScriptWordsMustNotBeCounted" not in p.body_text
    assert 0 < p.text_html_ratio < 1


def test_metrics_and_target_keyword_signals_are_explainable():
    p = page("https://example.com/", "Office space is helpful. Office space is popular.")
    audit = Audit(p.url, pages=[p])
    analyze_audit(audit, {p.url: ["office space"]})
    c = p.content
    assert c["method"] == "explainable_heuristics"
    assert c["nlp_backend"] == "basic"
    assert c["named_entities"] is None
    assert 0 <= c["quality_score"] <= 100
    assert c["keywords"]["office space"]["occurrences"] >= 2
    assert c["keywords"]["office space"]["in_h1"]
    assert c["heading_level_jumps"] == 1
    codes = {i.code for i in detect(audit)}
    assert "heading_level_jump" in codes


def test_repetition_is_scoped_to_audit_and_duplicate_body_recognized():
    text = "Thoughtful workplace design helps teams collaborate effectively in offices."
    first = page("https://example.com/a", text)
    second = page("https://example.com/b", text)
    third = page("https://example.com/c", text + " Added distinct supporting information.")
    audit = Audit("https://example.com/", pages=[first, second, third])
    analyze_audit(audit)
    assert second.url in first.content["exact_duplicate_urls"]
    assert first.content["boilerplate_ratio"] == 1
    assert first.content["uniqueness_proxy"] == 0
    assert third.content["exact_duplicate_urls"] == []


def test_keyword_stuffing_is_a_review_flag_not_ranking_claim():
    p = page("https://example.com/", ("coffee " * 40) + "is used in an example.")
    audit = Audit(p.url, pages=[p])
    analyze_audit(audit, {p.url: ["coffee"]})
    codes = {i.code for i in detect(audit)}
    assert "keyword_stuffing" in codes
    assert "keyword_missing_title" in codes
    assert p.content["keywords"]["coffee"]["density_percent"] > 5


def test_ineligible_pages_do_not_get_content_score():
    from seo_fixer.core import Page
    p = Page("https://example.com/no", status=404)
    audit = Audit("https://example.com/", pages=[p])
    analyze_audit(audit)
    assert p.content == {}
