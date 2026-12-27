import csv

import pytest

from seo_fixer.core import Audit, Issue, Link, Page
from seo_fixer.detectors import RULES, catalog, detect
from seo_fixer.detector_registry import (
    IMPACT_LEVELS,
    DetectorConfig,
    DetectorSpec,
    clear_custom_detectors,
    effort_for,
    impact_for,
    known_codes,
    register_detector,
    unregister_detector,
)
from seo_fixer.links import graph_issues, link_graph
from seo_fixer.recommendations import prioritize_fixes
from seo_fixer.report import export


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_custom_detectors()
    yield
    clear_custom_detectors()


def _page(**kw) -> Page:
    base = dict(
        url="https://example.com/", status=200, final_url="https://example.com/",
        content_type="text/html",
        title="A sufficiently descriptive page title for testing purposes",
        description="x" * 100, h1=["Heading"], canonicals=["https://example.com/"],
        language="en", viewport="width=device-width", word_count=400,
    )
    base.update(kw)
    return Page(**base)


def _audit(*pages: Page) -> Audit:
    audit = Audit("https://example.com/")
    audit.pages = list(pages)
    return audit


def test_catalog_is_complete_and_enriched():
    specs = catalog()
    codes = {s.code for s in specs}
    assert set(RULES) <= codes
    for spec in specs:
        assert spec.impact in IMPACT_LEVELS
        assert spec.effort
        assert spec.page_types
        assert spec.description
        assert spec.severity in {"high", "medium", "low", "info"}


def test_default_config_matches_historical_thresholds():
    # A borderline title (29 chars) is "short" under the default minimum of 30.
    audit = _audit(_page(title="x" * 29))
    codes = {i.code for i in detect(audit)}
    assert "short_title" in codes


def test_configurable_thresholds_change_results():
    audit = _audit(_page(title="x" * 29))
    relaxed = DetectorConfig(title_min_length=10)
    assert "short_title" not in {i.code for i in detect(audit, config=relaxed)}

    audit2 = _audit(_page(word_count=200))
    strict = DetectorConfig(thin_content_min_words=300)
    assert "thin_content" in {i.code for i in detect(audit2, config=strict)}


def test_slow_response_is_opt_in():
    audit = _audit(_page(elapsed_ms=4000))
    assert "slow_response" not in {i.code for i in detect(audit)}
    flagged = detect(audit, config=DetectorConfig(slow_response_ms=1000))
    slow = [i for i in flagged if i.code == "slow_response"]
    assert slow and slow[0].severity == "medium"


def test_invalid_config_is_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        DetectorConfig(title_min_length=-1)
    with pytest.raises(ValueError, match="cannot exceed"):
        DetectorConfig(title_min_length=90, title_max_length=10)


def test_custom_detector_runs_and_respects_enabled():
    spec = DetectorSpec(
        code="custom:no_trailing_slash", severity="low", impact="low", effort="small",
        description="Flags URLs without a trailing slash.",
        recommendation="Add a trailing slash or canonicalize.",
    )

    def detector(audit, config):
        return [
            Issue("custom:no_trailing_slash", "low", p.url, "No trailing slash.",
                  "Add a trailing slash or canonicalize.")
            for p in audit.pages if not p.url.rstrip().endswith("/")
        ]

    register_detector(spec, detector)
    audit = _audit(_page(url="https://example.com/a", final_url="https://example.com/a"))
    assert "custom:no_trailing_slash" in {i.code for i in detect(audit)}
    # Custom codes are valid in the enabled set and can be selected exclusively.
    assert "custom:no_trailing_slash" in known_codes(RULES)
    only = detect(audit, enabled={"custom:no_trailing_slash"})
    assert {i.code for i in only} == {"custom:no_trailing_slash"}
    # And filtered out when another detector is selected.
    assert "custom:no_trailing_slash" not in {i.code for i in detect(audit, enabled={"missing_title"})}


def test_custom_detector_validation():
    with pytest.raises(ValueError, match="severity"):
        register_detector(
            DetectorSpec(code="custom:x", severity="critical", description="d", recommendation="r"),
            lambda a, c: [],
        )
    with pytest.raises(ValueError, match="collides"):
        register_detector(
            DetectorSpec(code="missing_title", severity="low", description="d", recommendation="r"),
            lambda a, c: [],
        )


def test_custom_detector_must_emit_matching_issue_code():
    spec = DetectorSpec(code="custom:wrong", severity="low", description="d", recommendation="r")
    register_detector(spec, lambda a, c: [Issue("some_other_code", "low", "u", "m", "r")])
    with pytest.raises(ValueError, match="mismatched code"):
        detect(_audit(_page()))
    unregister_detector("custom:wrong")


def test_unknown_detector_still_rejected():
    with pytest.raises(ValueError, match="Unknown detectors"):
        detect(_audit(_page()), {"does_not_exist"})


def test_noindex_inlinked_detector():
    home = Page(url="https://example.com/", status=200, content_type="text/html",
                links=[Link("https://example.com/hidden")])
    hidden = Page(url="https://example.com/hidden", status=200, content_type="text/html",
                  robots="noindex,follow")
    audit = _audit(home, hidden)
    graph = link_graph(audit)
    issues = graph_issues(audit, graph)
    noindex = [i for i in issues if i.code == "noindex_inlinked"]
    assert noindex and noindex[0].url == "https://example.com/hidden"
    # Not raised when nothing links to the noindex page.
    lonely = _audit(Page(url="https://example.com/x", status=200,
                         content_type="text/html", robots="noindex"))
    assert not [i for i in graph_issues(lonely, link_graph(lonely)) if i.code == "noindex_inlinked"]


def test_impact_effort_surface_in_report_and_recommendations(tmp_path):
    audit = _audit(_page(title="", description=""))  # forces high/medium findings
    issues = detect(audit)
    summary = export(audit, issues, tmp_path)
    assert "issues_by_impact" in summary
    assert summary["top_issue_categories"]
    assert all("impact" in c and "effort" in c for c in summary["top_issue_categories"])
    with (tmp_path / "issues.csv").open(encoding="utf-8-sig") as fp:
        header = next(csv.reader(fp))
    assert "impact" in header and "effort" in header

    recs = prioritize_fixes(issues, {"nodes": []})
    assert recs and "impact" in recs[0] and "effort" in recs[0]
    assert recs[0]["impact"] == impact_for(recs[0]["code"], recs[0]["severity"])
    assert recs[0]["effort"] == effort_for(recs[0]["code"], recs[0]["severity"])
