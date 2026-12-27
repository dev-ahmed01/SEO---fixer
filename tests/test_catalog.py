"""Tests for the technical-SEO issue catalog.

The completeness test (`test_every_detector_has_a_catalog_entry`) keeps the catalog in
lockstep with the live detectors: a new or renamed detector code that is not catalogued
fails the build, as does a catalogued "implemented" code with no detector.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from seo_fixer import catalog as cat
from seo_fixer.detectors import RULES

CATALOG_JSON = Path(__file__).resolve().parent.parent / "docs" / "issue-catalog.json"


def test_every_detector_has_an_implemented_catalog_entry():
    implemented = {e.id for e in cat.CATALOG if e.status == "implemented"}
    assert implemented == set(RULES), (
        "catalog implemented set drifted from detectors.RULES: "
        f"{sorted(implemented ^ set(RULES))}")


def test_implemented_entries_match_rules_severity_and_recommendation():
    for e in cat.CATALOG:
        if e.status == "implemented":
            severity, recommendation = RULES[e.id]
            assert e.severity == severity
            assert e.recommendation == recommendation
            assert e.detector == e.id


def test_planned_entries_have_no_detector():
    for e in cat.CATALOG:
        if e.status == "planned":
            assert e.detector is None
            assert e.severity in {"high", "medium", "low", "info"}


def test_ids_are_unique():
    ids = [e.id for e in cat.CATALOG]
    assert len(ids) == len(set(ids))


def test_every_entry_has_a_known_category():
    for e in cat.CATALOG:
        assert e.category in cat.CATEGORIES


def test_impact_is_derived_consistently():
    for e in cat.CATALOG:
        expected = "major" if e.severity in {"high", "medium"} else "minor"
        assert e.impact == expected == cat.impact_of(e.severity)


def test_indexes_partition_the_catalog():
    total = len(cat.CATALOG)
    assert sum(len(v) for v in cat.BY_IMPACT.values()) == total
    assert sum(len(v) for v in cat.BY_STATUS.values()) == total
    assert sum(len(v) for v in cat.BY_SEVERITY.values()) == total
    assert sum(len(v) for v in cat.BY_CATEGORY.values()) == total
    assert set(cat.BY_IMPACT) == {"major", "minor"}
    assert set(cat.BY_STATUS) == {"implemented", "planned"}


def test_by_id_lookup_and_get():
    for e in cat.CATALOG:
        assert cat.BY_ID[e.id] is e
        assert cat.get(e.id) is e
    with pytest.raises(KeyError):
        cat.get("no_such_issue_code")


def test_filter_entries_combines_facets():
    majors = cat.filter_entries(impact="major")
    assert majors and all(e.impact == "major" for e in majors)
    planned_security = cat.filter_entries(category="security", status="planned")
    assert planned_security and all(
        e.category == "security" and e.status == "planned" for e in planned_security)


def test_to_dict_is_json_serializable_and_indexed():
    d = cat.to_dict()
    json.dumps(d)  # must not raise
    assert len(d["issues"]) == len(cat.CATALOG)
    assert set(d["index"]) == {"by_id", "by_category", "by_impact", "by_status", "by_severity"}
    # every id in an index resolves to a real entry
    for ids in d["index"]["by_category"].values():
        for issue_id in ids:
            assert issue_id in cat.BY_ID


def test_summary_counts_are_consistent():
    s = cat.summary()
    assert s["total"] == len(cat.CATALOG)
    assert s["implemented"] + s["planned"] == s["total"]
    assert s["major"] + s["minor"] == s["total"]
    per_cat_total = sum(c["total"] for c in s["by_category"].values())
    assert per_cat_total == s["total"]


def test_committed_catalog_json_matches_module():
    assert CATALOG_JSON.is_file(), "commit docs/issue-catalog.json"
    on_disk = json.loads(CATALOG_JSON.read_text(encoding="utf-8"))
    assert on_disk == cat.to_dict(), (
        "docs/issue-catalog.json is stale; regenerate with "
        "`seo-fixer catalog --format json --output docs/issue-catalog.json`")


def test_cli_catalog_json_and_rejects_unknown_category(capsys):
    from seo_fixer.cli import main
    assert main(["catalog", "--format", "json", "--category", "mobile"]) == 0
    out = capsys.readouterr().out
    rows = json.loads(out)
    assert rows and all(r["category"] == "mobile" for r in rows)
    with pytest.raises(SystemExit):
        main(["catalog", "--category", "not_a_category"])
