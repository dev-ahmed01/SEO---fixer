"""End-to-end workflow test that never makes an external network request."""
import asyncio
import json

from seo_fixer import cli
from seo_fixer.anomalies import history_regressions
from seo_fixer.core import Audit, Page, extract_html
from seo_fixer.history import store_run
from seo_fixer.links import link_graph
from seo_fixer.report import export


def test_combined_crawl_pipeline_produces_all_reports(monkeypatch, tmp_path):
    url = "https://example.com/"
    page = extract_html(url, """
        <html lang="en"><head><title>Sample office page title</title>
        <meta name="description" content="Example sample description for the office webpage."/>
        </head><body><main><h1>Offices</h1>
        <p>This is the primary content for our office page.</p>
        <a href="/next">Next</a></main></body></html>
    """)
    class FakeCrawler:
        def __init__(self, config):
            self.config = config
        async def crawl(self):
            assert self.config.start_url == url
            return Audit(url, pages=[page])

    monkeypatch.setattr(cli, "Crawler", FakeCrawler)
    out = tmp_path / "audit"
    history = tmp_path / "history.sqlite"
    options = cli.build_parser().parse_args([
        "crawl", url, "--output", str(out),
        "--history-db", str(history),
        "--keyword", "office",
    ])
    summary, comparisons = asyncio.run(cli._execute(options, None))
    assert summary["total_pages"] == 1
    assert summary["content_pages"] == 1
    assert comparisons == 0
    required = {
        "summary.json", "pages.csv", "issues.csv", "content.csv",
        "report.md", "graph.json", "graph.html", "performance.csv",
        "mobile.csv", "fix_proposals.json", "anomalies.json",
    }
    assert required <= {p.name for p in out.iterdir()}
    assert "PageSpeed Insights samples" in (out / "report.md").read_text()
    assert "Link architecture" in (out / "report.md").read_text()
    assert json.loads((out / "fix_proposals.json").read_text())["mode"] == "review_only_no_mutations"
    assert history.exists()


def test_historical_http_regression_on_non_html_error_page(tmp_path):
    initial = Audit("https://example.com/", [Page(
        "https://example.com/", status=200, content_type="text/html",
        content={"quality_score": 85, "word_count": 200, "suggestions": []}
    )])
    root = tmp_path / "previous"
    summary = export(initial, [], root)
    path = tmp_path / "history.sqlite"
    store_run(path, summary, link_graph(initial), [], [])
    broken = Audit("https://example.com/", [Page("https://example.com/", status=404)])
    changes = history_regressions(broken, str(path))
    assert len(changes) == 1
    assert changes[0]["signal"] == "http_regression"
