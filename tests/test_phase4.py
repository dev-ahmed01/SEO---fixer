import csv
import json

import httpx
import pytest

from seo_fixer.anomalies import anomaly_issues
from seo_fixer.cli import build_parser
from seo_fixer.core import Audit, Issue, Page
from seo_fixer.crawler import CrawlConfig, Crawler
from seo_fixer.intent import read_intent_labels
from seo_fixer.learning import read_priority_csv, read_training_csv
from seo_fixer.recommendations import export_proposals, prioritize_fixes


def test_proposals_are_review_only(tmp_path):
    graph = {"nodes": [
        {"id": "https://example.com/a", "link_flow": .5},
        {"id": "https://example.com/b", "link_flow": .1},
    ]}
    issues = [
        Issue("missing_title", "high", "https://example.com/a", "missing", "Set title"),
        Issue("thin_content", "low", "https://example.com/b", "short", "Review content"),
    ]
    proposals = prioritize_fixes(issues, graph, {"https://example.com/a": 100})
    assert proposals[0]["url"] == "https://example.com/a"
    assert proposals[0]["approval_required"] is True
    output = tmp_path / "proposals.json"
    export_proposals(proposals, output)
    assert json.loads(output.read_text())["mode"] == "review_only_no_mutations"


def test_priority_csv_validates_and_cli_supports_phase_commands(tmp_path):
    path = tmp_path / "priorities.csv"
    path.write_text("url,priority\nhttps://example.com/a,200\nhttps://example.com/b,10\n")
    assert read_priority_csv(path)["https://example.com/a"] == 200
    path.write_text("url,priority\nhttps://example.com/a,nan\n")
    with pytest.raises(ValueError, match="finite"):
        read_priority_csv(path)
    parser = build_parser()
    assert parser.parse_args(["crawl", "https://example.com", "--pagespeed",
                              "--mobile-check", "--ml-anomalies"]).pagespeed
    assert parser.parse_args(["train-importance", "--csv", "x", "--output", "y"]).command == "train-importance"
    assert parser.parse_args(["ranking-study", "--csv", "x", "--output", "y"]).command == "ranking-study"
    assert parser.parse_args(["train-intent", "--csv", "x", "--base-model", "b",
                              "--output", "y"]).command == "train-intent"


@pytest.mark.asyncio
async def test_priority_schedules_discovered_pages_before_lower_scores():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/":
            body = '<html><a href="/low">low</a><a href="/high">high</a></html>'
        else:
            body = "<html><h1>Detail</h1></html>"
        return httpx.Response(200, text=body, headers={"content-type": "text/html"})
    cfg = CrawlConfig("https://example.com/", max_pages=3, concurrency=1,
                      delay=0, allow_private=True,
                      priority_scores={"https://example.com/high": 10,
                                       "https://example.com/low": 1})
    result = await Crawler(cfg, httpx.MockTransport(handler)).crawl()
    assert calls.index("/high") < calls.index("/low")
    assert len(result.pages) == 3


def test_intent_training_input_validation(tmp_path):
    file = tmp_path / "intent.csv"
    file.write_text("site,keyword,intent\ncompany,office rent,unknown\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid intent"):
        read_intent_labels(file)


def test_ml_training_schema_rejects_leaky_incomplete_data(tmp_path):
    path = tmp_path / "missing.csv"
    path.write_text("site,url,future_organic_sessions\nA,https://a.com,10\n")
    with pytest.raises(ValueError, match="Training CSV"):
        read_training_csv(path)


def test_anomaly_flags_stay_review_only():
    items = anomaly_issues(
        [{"url": "https://example.com", "outlier_score": -.08,
          "observation": "Unusual multivariate metrics"}],
        [{"url": "https://example.com/b", "signal": "body_text_shrink",
          "previous": 200, "current": 80,
          "note": "Extracted word count decreased by more than 40%."}],
    )
    assert {i.code for i in items} == {"page_metric_outlier", "historical_regression"}
