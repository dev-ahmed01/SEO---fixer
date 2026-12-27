"""Privacy-conscious Apache/Nginx access-log analysis.

CLI-only: file is processed locally; IP addresses, referrers and raw user
agents are never written to the outputs. User-agent identities are unverified.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime
import gzip
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit

from seo_fixer.foundation.core import normalize_url, same_host

COMBINED = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<timestamp>[^\]]+)\] '
    r'"(?P<request>[^"]*)" (?P<status>\d{3}) (?P<bytes>\d+|-)'
    r'(?: "[^"]*" "(?P<agent>[^"]*)")?.*$'
)
BOT = re.compile(r"bot|spider|crawler|slurp", re.I)
MAX_LINE_BYTES = 16_384
MAX_FILE_LINES = 2_000_000

def identify_user_agent(value: str) -> str:
    """Unverified label only. Spoofed Googlebot user agents are possible."""
    lowered = value.lower()
    if "googlebot" in lowered:
        return "claimed_googlebot"
    if "bingbot" in lowered:
        return "claimed_bingbot"
    if BOT.search(lowered):
        return "other_bot_claim"
    return "other"

def _parse_line(line: str, format_name: str) -> dict | None:
    if format_name == "auto":
        format_name = "jsonl" if line.lstrip().startswith("{") else "combined"
    if format_name == "combined":
        match = COMBINED.match(line)
        if not match:
            return None
        record = match.groupdict()
        try:
            day = datetime.strptime(record["timestamp"], "%d/%b/%Y:%H:%M:%S %z").date().isoformat()
            request = record["request"].split()
            if len(request) < 2:
                return None
            return {
                "date": day, "path": request[1], "method": request[0].upper(),
                "status": int(record["status"]), "agent": record["agent"] or "",
            }
        except (ValueError, OverflowError):
            return None
    if format_name == "jsonl":
        try:
            raw = json.loads(line)
            if not isinstance(raw, dict):
                return None
            date_raw = str(raw.get("time_iso8601") or raw.get("timestamp") or "")
            if "T" in date_raw:
                day = datetime.fromisoformat(date_raw.replace("Z", "+00:00")).date().isoformat()
            else:
                day = datetime.strptime(date_raw, "%d/%b/%Y:%H:%M:%S %z").date().isoformat()
            path = raw.get("request_uri") or raw.get("path")
            request = str(raw.get("request", ""))
            pieces = request.split()
            method = pieces[0].upper() if pieces else "GET"
            if not path and len(pieces) >= 2:
                path = pieces[1]
            status = int(raw.get("status"))
            return {
                "date": day, "path": path, "method": method, "status": status,
                "agent": str(raw.get("http_user_agent") or raw.get("user_agent") or ""),
            }
        except (ValueError, TypeError, KeyError, OverflowError):
            return None
    raise ValueError("Log format must be auto, combined or jsonl")

def _clean_url(path: object, site_url: str) -> str | None:
    if not isinstance(path, str) or not path or len(path) > 2048:
        return None
    # Skip malformed request-targets and network-path references.
    if path.startswith("/") and not path.startswith("//"):
        parsed_site = urlsplit(site_url)
        location = parsed_site.scheme + "://" + parsed_site.netloc + path
    elif path.startswith("http://") or path.startswith("https://"):
        location = path
    else:
        return None
    try:
        url = normalize_url(location)
    except ValueError:
        return None
    # Remove all query parameters: access logs may contain personal data or tokens.
    pieces = urlsplit(url)
    redacted = urlunsplit((pieces.scheme, pieces.netloc, pieces.path, "", ""))
    return redacted if same_host(redacted, site_url) else None

def _read_lines(path: Path):
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as handle:
        while True:
            line = handle.readline(MAX_LINE_BYTES + 1)
            if not line:
                break
            if len(line) > MAX_LINE_BYTES:
                # Drain this one record in bounded chunks instead of allocating
                # an attacker-controlled multi-megabyte line.
                while line and not line.endswith("\n"):
                    line = handle.readline(MAX_LINE_BYTES + 1)
                yield None
                continue
            yield line

def _csv_write(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(fp, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            safe = {}
            for field in columns:
                value = str(row.get(field, ""))
                safe[field] = "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
            writer.writerow(safe)

def analyze_log_file(
    log_file: str | Path, site_url: str, output: str | Path,
    crawl_summary: str | Path | None = None, *,
    log_format: str = "auto", max_lines: int = 1_000_000,
) -> dict:
    """Analyze bounded access-log files, store aggregate-only data.

    No evidence of verified Googlebot: user-agent strings are not authenticated.
    Differences against a bounded crawl are NOT verified orphan/indexing facts.
    """
    if log_format not in {"auto", "combined", "jsonl"}:
        raise ValueError("Log format must be auto, combined or jsonl")
    if not 1 <= max_lines <= MAX_FILE_LINES:
        raise ValueError("max_lines must be between 1 and 2,000,000")
    site = normalize_url(site_url)
    source = Path(log_file)
    if not source.is_file():
        raise FileNotFoundError(str(source))
    daily = Counter()
    statuses = Counter()
    agents = Counter()
    page_views = Counter()
    problematic = Counter()
    potential_traps = Counter()
    read = 0
    accepted = 0
    discarded = Counter()
    for line in _read_lines(source):
        if read >= max_lines:
            break
        read += 1
        if line is None or len(line.encode("utf-8", errors="replace")) > MAX_LINE_BYTES:
            discarded["oversized_line"] += 1
            continue
        record = _parse_line(line, log_format)
        if not record:
            discarded["unparseable"] += 1
            continue
        if record["method"] not in {"GET", "HEAD"} or not 100 <= record["status"] <= 599:
            discarded["unsupported_request"] += 1
            continue
        url = _clean_url(record["path"], site)
        if not url:
            discarded["out_of_scope_or_invalid_url"] += 1
            continue
        accepted += 1
        group = identify_user_agent(record["agent"])
        date = record["date"]
        status = record["status"]
        daily[(date, group)] += 1
        statuses[(str(status), group)] += 1
        agents[group] += 1
        # Retain URL-level aggregate counts only; no IP, referer or UA string.
        page_views[(url, group)] += 1
        if status >= 400:
            problematic[(url, str(status))] += 1
        elif status in {301, 302, 307, 308}:
            potential_traps["redirect_requests"] += 1
        if "?" in record["path"]:
            potential_traps["query_parameter_requests"] += 1
        if len(record["path"]) >= 220:
            potential_traps["long_request_targets"] += 1
    crawl_gap = {}
    if crawl_summary is not None:
        audit = json.loads(Path(crawl_summary).read_text(encoding="utf-8"))
        start = normalize_url(str(audit.get("start_url", "")))
        if not same_host(start, site):
            raise ValueError("Crawl summary belongs to a different hostname")
        observed = {url for url, _ in page_views}
        sampled = {normalize_url(p["url"]) for p in audit.get("pages", [])
                   if isinstance(p, dict) and isinstance(p.get("url"), str)
                   and same_host(normalize_url(p["url"]), site)}
        crawl_gap = {
            "observed_not_in_crawl_sample": sorted(observed - sampled)[:100],
            "crawled_not_observed_in_log_sample": sorted(sampled - observed)[:100],
            "note": "Sample mismatch only: not proof of orphan pages, indexing, or Googlebot identity.",
        }
    result = {
        "site": site,
        "lines_processed": read,
        "accepted_requests": accepted,
        "discarded": dict(discarded),
        "agent_claims": dict(agents),
        "status_by_agent": [
            {"status": status, "agent_claim": group, "requests": count}
            for (status, group), count in sorted(statuses.items())
        ],
        "daily": [
            {"date": date, "agent_claim": group, "requests": count}
            for (date, group), count in sorted(daily.items())
        ],
        "top_error_urls": [
            {"url": url, "status": int(status), "requests": count}
            for (url, status), count in problematic.most_common(50)
        ],
        "potential_crawl_waste": dict(potential_traps),
        "sample_comparison": crawl_gap,
        "privacy": "Aggregated only: source IPs, referrers and raw user agents are not saved.",
        "verification": "Googlebot/Bingbot labels come from unverified user-agent claims.",
    }
    dest = Path(output)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "log_report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    _csv_write(dest / "daily_crawl_activity.csv", result["daily"], ["date", "agent_claim", "requests"])
    _csv_write(dest / "error_requests.csv", result["top_error_urls"], ["url", "status", "requests"])
    return result
