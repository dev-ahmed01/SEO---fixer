import gzip
import json

from seo_fixer.cli import build_parser
from seo_fixer.log_analysis import analyze_log_file, identify_user_agent


def combined(ip, path, status, agent, when="12/Dec/2026:12:20:00 +0000"):
    return (f'{ip} - - [{when}] "GET {path} HTTP/1.1" {status} 120 '
            f'"-" "{agent}"\n')


def test_combined_gzip_log_preserves_no_personal_metadata(tmp_path):
    log = tmp_path / "access.log.gz"
    content = "".join([
        combined("192.0.2.1", "/", 200, "Googlebot/2.1"),
        combined("192.0.2.2", "/broken?utm_campaign=summer&access_token=PRIVATE_QUERY_TOKEN", 404, "Bingbot/2"),
        combined("192.0.2.3", "/campaign?q=1", 301, "Mozilla/5"),
        combined("192.0.2.4", "https://outside.example/x", 200, "Googlebot"),
        "bad log line\n",
    ])
    with gzip.open(log, "wt") as fp:
        fp.write(content)
    dest = tmp_path / "report"
    result = analyze_log_file(log, "https://example.com/", dest)
    assert result["accepted_requests"] == 3
    assert result["agent_claims"] == {
        "claimed_googlebot": 1, "claimed_bingbot": 1, "other": 1,
    }
    assert result["discarded"]["unparseable"] == 1
    assert result["discarded"]["out_of_scope_or_invalid_url"] == 1
    assert result["top_error_urls"][0]["url"] == "https://example.com/broken"
    assert result["potential_crawl_waste"]["redirect_requests"] == 1
    serialized = json.dumps(result)
    assert "192.0.2" not in serialized
    assert "Mozilla/5" not in serialized
    assert "Googlebot/2.1" not in serialized
    assert "PRIVATE_QUERY_TOKEN" not in serialized
    assert "claimed_googlebot" in serialized
    assert (dest / "daily_crawl_activity.csv").exists()
    assert (dest / "error_requests.csv").exists()


def test_crawl_comparison_is_sample_mismatch_not_orphan_fact(tmp_path):
    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps({
        "start_url": "https://example.com/",
        "pages": [{"url":"https://example.com/"},
                  {"url":"https://example.com/not-seen-in-logs"}],
    }))
    log = tmp_path / "access.log"
    log.write_text(combined("203.0.113.5", "/discovered-through-logs", 200, "Mozilla"))
    result = analyze_log_file(log, "https://example.com/", tmp_path / "out",
                              crawl_summary=summary)
    gap = result["sample_comparison"]
    assert "https://example.com/discovered-through-logs" in gap["observed_not_in_crawl_sample"]
    assert "not proof" in gap["note"]
    parser = build_parser()
    args = parser.parse_args(["analyze-logs","--site-url","https://example.com/",
                              "--log-file",str(log),"--output",str(tmp_path / "out2")])
    assert args.command == "analyze-logs"


def test_jsonl_log_and_request_capping(tmp_path):
    lines = [
        json.dumps({"time_iso8601":"2026-12-10T00:00:00+00:00",
                    "request_uri":"/page","request":"GET /page HTTP/1.1",
                    "status":200,"http_user_agent":"Googlebot"}),
        json.dumps({"time_iso8601":"2026-12-10T00:00:00Z",
                    "request_uri":"/page2","status":503,"http_user_agent":"custom bot"}),
    ]
    path = tmp_path / "web.jsonl"
    path.write_text("\n".join(lines) + "\n")
    result = analyze_log_file(path, "https://example.com", tmp_path / "output",
                              max_lines=1, log_format="jsonl")
    assert result["lines_processed"] == 1
    assert result["agent_claims"]["claimed_googlebot"] == 1
    assert identify_user_agent("googlebot-like string") == "claimed_googlebot"



def test_oversized_log_record_does_not_prevent_following_valid_request(tmp_path):
    path = tmp_path / "malicious.log"
    path.write_text("x" * 200_000 + "\n" + combined("192.0.2.7","/safe",200,"Mozilla"))
    outcome = analyze_log_file(path, "https://example.com/", tmp_path / "aggregate")
    assert outcome["lines_processed"] == 2
    assert outcome["accepted_requests"] == 1
    assert outcome["discarded"]["oversized_line"] == 1
    assert "x" * 100 not in (tmp_path / "aggregate/log_report.json").read_text()
