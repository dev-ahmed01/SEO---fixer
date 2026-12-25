import asyncio
import json

import httpx
import pytest

from seo_fixer.advanced import save_technical, technical_issues
from seo_fixer.core import Audit, Link, Page
from seo_fixer.history import load_page_history, load_runs, store_run
from seo_fixer.links import export_graph, graph_issues, link_graph
from seo_fixer.mobile import assess_mobile_snapshots
from seo_fixer.performance import parse_pagespeed, pagespeed_for_pages
from seo_fixer.report import export


def sample():
    one = Page("https://example.com/", status=200, links=[
        Link("https://example.com/about"), Link("https://example.com/about"),
        Link("https://other.com/"), Link("https://example.com/p=2")])
    two = Page("https://example.com/about", status=200, links=[
        Link("https://example.com/")])
    three = Page("https://example.com/unlinked", status=200)
    return Audit("https://example.com/", [one, two, three])


def test_graph_pagerank_and_sample_limited_orphan(tmp_path):
    audit = sample()
    graph = link_graph(audit)
    assert len(graph["nodes"]) == 3
    assert len(graph["edges"]) == 2
    assert abs(sum(n["link_flow"] for n in graph["nodes"]) - 1) < .00001
    node = next(n for n in graph["nodes"] if n["id"].endswith("/unlinked"))
    assert node["unlinked_in_sample"]
    assert not next(n for n in graph["nodes"] if n["id"].endswith("/about"))["unlinked_in_sample"]
    assert graph["external_domain_links"]["other.com"] == 1
    issues = graph_issues(audit, graph)
    assert "unlinked_in_sample" in {i.code for i in issues}
    export_graph(graph, tmp_path)
    assert (tmp_path / "graph.json").exists()
    html = (tmp_path / "graph.html").read_text()
    assert "d3.forceSimulation" in html
    assert "link-flow proxy" in html.lower()


def test_pagespeed_extracts_lighthouse_and_crux_without_guessing_missing_values():
    fixture = {
        "lighthouseResult": {
            "lighthouseVersion": "12.0",
            "categories": {"performance": {"score": .74}},
            "audits": {
                "largest-contentful-paint": {"numericValue": 2970.1},
                "cumulative-layout-shift": {"numericValue": .13},
                "render-blocking-resources": {
                    "score": .2, "title": "Eliminate render-blocking resources",
                },
            },
        },
        "loadingExperience": {"metrics": {
            "LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 3100},
            "INTERACTION_TO_NEXT_PAINT": {"percentile": 220},
            "CUMULATIVE_LAYOUT_SHIFT_SCORE": {"percentile": 14},
        }},
    }
    result = parse_pagespeed(fixture, "https://example.com", "mobile")
    assert result["lab_score"] == 74
    assert result["lab_lcp_ms"] == 2970.1
    assert result["field_lcp_ms"] == 3100
    assert result["field_inp_ms"] == 220
    assert result["lab_tbt_ms"] is None
    assert result["field_cls"] == .14
    assert result["field_data_source"] == "url"
    assert result["opportunities"][0]["id"] == "render-blocking-resources"
    assert parse_pagespeed({}, "https://example.com", "mobile")["field_inp_ms"] is None


@pytest.mark.asyncio
async def test_pagespeed_adapter_mocked_and_masked_errors():
    def handler(request):
        if request.url.params["url"].endswith("/broken"):
            return httpx.Response(429, text="key leaked in error")
        return httpx.Response(200, json={
            "lighthouseResult": {"categories": {"performance": {"score": .9}}}
        })
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await pagespeed_for_pages(
            ["https://example.com/", "https://example.com/broken"],
            api_key="SENSITIVE", client=client, allow_private=True, delay=0,
        )
    assert result[0]["lab_score"] == 90
    assert result[1]["error"]
    assert "SENSITIVE" not in json.dumps(result)


def test_mobile_parity_flags_and_no_official_mft_claim():
    desktop = {"status": 200, "final_url": "https://example.com/a",
               "text": " ".join(f"content{i}" for i in range(50))}
    mobile = {"status": 404, "final_url": "https://example.com/mobile-other",
              "text": " ".join(f"other{i}" for i in range(50)),
              "scroll_width": 480, "viewport_width": 390,
              "small_targets": 3, "small_text": 2, "unsupported_media": 1}
    output = assess_mobile_snapshots("https://example.com/a", desktop, mobile)
    assert {"mobile_http_error", "mobile_redirect_mismatch", "mobile_content_parity",
            "mobile_horizontal_overflow", "small_touch_targets", "small_mobile_text"} <= set(output["flags"])
    assert "unsupported_mobile_media" in output["flags"]
    assert "not_google_mft" in output["method"]
    assert output["mobile_score"] < 50


def test_history_and_advanced_artifacts(tmp_path):
    audit = sample()
    graph = link_graph(audit)
    issue_list = graph_issues(audit, graph)
    reportdir = tmp_path / "audit"
    summary = export(audit, issue_list, reportdir)
    save_technical(reportdir, graph, [{
        "url": "https://example.com/", "strategy": "mobile",
        "lab_score": 42, "field_inp_ms": 400, "opportunities": [],
    }], [{
        "url": "https://example.com/", "flags": ["small_touch_targets"],
        "parity_jaccard": .8, "small_targets": 1,
    }])
    assert (reportdir / "performance.csv").exists()
    assert (reportdir / "mobile.csv").exists()
    findings = technical_issues([
        {"url": "https://example.com/", "strategy": "mobile",
         "lab_score": 42, "field_inp_ms": 400, "field_data_source": "url", "error": ""}
    ], [{"url": "https://example.com/", "flags": ["small_touch_targets"]}])
    assert {"low_lab_performance", "field_vital_needs_review", "small_touch_targets"} <= {i.code for i in findings}
    path = tmp_path / "runs.sqlite"
    first = store_run(path, summary, graph, [], [])
    second = store_run(path, summary, graph, [], [])
    assert second == first + 1
    assert len(load_runs(path, "https://example.com/")) == 2
    assert len(load_page_history(path, "https://example.com/about")) == 2
