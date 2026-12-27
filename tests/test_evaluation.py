"""Tests for the offline detector-accuracy evaluation harness and corpus.

The committed baseline regression guard (``test_no_regression_vs_baseline``) is the
operational payload: it fails if a future change to any evaluable detector degrades
measured precision/recall/F1 against the labeled corpus, or introduces a new
false-positive detector code.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from seo_fixer.corpus import INDUSTRIES, TEMPLATES, base_sites, build_corpus, pagination_site
from seo_fixer.detectors import RULES
from seo_fixer.evaluation import (
    EVALUABLE,
    LIVE_ONLY,
    evaluate,
    predicted_pairs,
    regressions,
    write_reports,
)

BASELINE = Path(__file__).resolve().parent.parent / "eval" / "baseline.json"


def test_evaluable_and_live_only_partition_rules():
    assert EVALUABLE | LIVE_ONLY == set(RULES)
    assert not (EVALUABLE & LIVE_ONLY)


def test_corpus_labels_are_evaluable_and_known():
    for site in base_sites():
        for page in site.pages:
            assert page.expected <= EVALUABLE, f"{site.name}:{page.url} labels non-evaluable"
            assert page.expected <= set(RULES)
            if page.clean:
                assert not page.expected, f"clean page {page.url} must expect nothing"


def test_build_corpus_is_deterministic():
    a = evaluate(build_corpus(100)).to_dict()
    b = evaluate(build_corpus(100)).to_dict()
    assert a == b


def test_build_corpus_reaches_requested_size_and_templates():
    sites = build_corpus(100)
    assert len(sites) == 100
    # Every distinct template is represented up front.
    names = {s.name.rsplit("-", 1)[0] for s in sites}
    for tmpl in TEMPLATES:
        prefix = tmpl(0, INDUSTRIES[0]).name.rsplit("-", 1)[0]
        assert prefix in names, f"template {prefix} missing from corpus"


def test_small_corpus_still_builds():
    assert len(build_corpus(5)) == 5


def test_predicted_pairs_never_returns_live_only_codes():
    for site in base_sites():
        for code, _url in predicted_pairs(site.audit()):
            assert code in EVALUABLE
            assert code not in LIVE_ONLY


def test_clean_pages_raise_no_evaluable_issue():
    for site in base_sites():
        audit = site.audit()
        fired = predicted_pairs(audit)
        built = {gp.url: gp for gp in site.pages}
        for code, url in fired:
            gp = built.get(url)
            if gp is not None and gp.clean:
                pytest.fail(f"clean page {url} wrongly flagged with {code}")


def test_harness_reports_full_structure():
    result = evaluate(base_sites())
    d = result.to_dict()
    assert d["sites"] == len(base_sites())
    assert d["pages"] > 0
    assert set(d["not_evaluated_live_only"]) == set(LIVE_ONLY)
    assert d["micro"]["recall"] == 1.0  # corpus is authored so every label is reachable
    assert "disclaimer" in d
    # Markdown renders without error and names the headline metric.
    assert "Detector accuracy evaluation" in result.to_markdown()


def test_coverage_of_evaluable_detectors_is_broad():
    result = evaluate(build_corpus(100))
    covered = {c for c, m in result.per_code.items() if (m.tp + m.fn) > 0}
    # Only the two documented heuristic composites may lack a positive example.
    assert EVALUABLE - covered <= {"low_content_score", "low_text_html_ratio"}


def test_baseline_file_exists_and_matches_current_schema():
    assert BASELINE.is_file(), "commit eval/baseline.json"
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert baseline["evaluable_codes"] == len(EVALUABLE)
    assert set(baseline["per_code"]) <= EVALUABLE


def test_no_regression_vs_baseline():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    current = evaluate(build_corpus(baseline["sites"], baseline.get("seed", 20251227))).to_dict()
    assert regressions(current, baseline, tolerance=0.0) == []


def test_regressions_detects_metric_drop():
    baseline = evaluate(build_corpus(20)).to_dict()
    worse = copy.deepcopy(baseline)
    worse["micro"]["precision"] = baseline["micro"]["precision"] - 0.2
    found = regressions(worse, baseline)
    assert any("micro precision regressed" in p for p in found)


def test_regressions_detects_new_false_positive_and_f1_drop():
    baseline = evaluate(build_corpus(20)).to_dict()
    worse = copy.deepcopy(baseline)
    worse["false_positives"].append(["missing_title", "https://made-up.example/x"])
    some_code = next(iter(worse["per_code"]))
    worse["per_code"][some_code]["f1"] = 0.0
    found = regressions(worse, baseline)
    assert any("new false-positive detector code" in p for p in found)
    assert any(f"`{some_code}` F1 regressed" in p for p in found)


def test_regressions_within_tolerance_pass():
    baseline = evaluate(build_corpus(20)).to_dict()
    slightly = copy.deepcopy(baseline)
    slightly["macro"]["f1"] = baseline["macro"]["f1"] - 0.01
    assert regressions(slightly, baseline, tolerance=0.05) == []


def test_write_reports_emits_json_and_markdown(tmp_path):
    result = evaluate(build_corpus(10))
    paths = write_reports(result, tmp_path)
    assert paths["json"].is_file() and paths["markdown"].is_file()
    loaded = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert loaded["sites"] == 10


def test_cli_evaluate_writes_reports_and_checks_baseline(tmp_path):
    from seo_fixer.cli import main
    out = tmp_path / "out"
    base = tmp_path / "base.json"
    assert main(["evaluate", "--sites", "6", "--output", str(out),
                 "--baseline", str(base), "--update-baseline"]) == 0
    assert base.is_file() and (out / "evaluation.json").is_file()
    # A second run against that baseline, writing reports elsewhere, passes --check.
    assert main(["evaluate", "--sites", "6", "--output", str(tmp_path / "out2"),
                 "--baseline", str(base), "--check"]) == 0


def test_cli_evaluate_rejects_baseline_overlapping_report(tmp_path):
    from seo_fixer.cli import main
    out = tmp_path / "out"
    out.mkdir()
    overlapping = out / "evaluation.json"
    overlapping.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main(["evaluate", "--sites", "5", "--output", str(out),
              "--baseline", str(overlapping), "--check"])
    assert exc.value.code == 2
    # The report writer must not have clobbered the baseline during the rejected run.
    assert overlapping.read_text(encoding="utf-8") == "{}"


def test_pagination_site_labels_excessive_pagination():
    site = pagination_site(0, "bookstore")
    result = evaluate([site])
    assert result.per_code["excessive_pagination"].tp >= 20
    assert result.per_code["excessive_pagination"].fp == 0
