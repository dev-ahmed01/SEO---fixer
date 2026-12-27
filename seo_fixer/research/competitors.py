"""Optional SERP inputs and comparative content gap analysis (not a ranking predictor)."""
from __future__ import annotations

import asyncio
import csv
from dataclasses import dataclass, asdict
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

import httpx

from seo_fixer.analyze.content import analyze_audit
from seo_fixer.foundation.core import Audit, normalize_url, same_host, validate_target
from seo_fixer.crawl.crawler import CrawlConfig, Crawler


@dataclass(frozen=True)
class Result:
    keyword: str
    url: str
    rank: int
    source: str = "imported"


def read_serp_csv(path: str | Path) -> list[Result]:
    """Expected columns: keyword,url,rank. Imported ranks are user-supplied, not verified."""
    results = []
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not {"keyword", "url", "rank"} <= set(reader.fieldnames or []):
            raise ValueError("SERP CSV requires keyword,url,rank columns")
        for row in reader:
            kw = (row["keyword"] or "").strip()
            if not kw or len(kw) > 120:
                raise ValueError("SERP keywords must have 1–120 characters")
            try:
                rank = int(row["rank"])
                url = normalize_url(row["url"])
            except (ValueError, TypeError) as exc:
                raise ValueError("SERP CSV contains an invalid URL or rank") from exc
            if not 1 <= rank <= 100:
                raise ValueError("SERP ranks must be between 1 and 100")
            results.append(Result(kw, url, rank))
            if len(results) > 500:
                raise ValueError("SERP CSV cannot exceed 500 rows")
    return results


async def legacy_google_results(
    keywords: list[str], api_key: str, engine_id: str,
    client: httpx.AsyncClient | None = None
) -> list[Result]:
    """For *existing* Google Custom Search API customers only; sunset 2027-01-01."""
    if not api_key or not engine_id:
        raise ValueError("Legacy Google search needs GOOGLE_CSE_API_KEY and GOOGLE_CSE_ID")
    if len(keywords) > 10:
        raise ValueError("No more than 10 SERP keywords per run")
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient(timeout=15, trust_env=False)
    results: list[Result] = []
    try:
        for kw in sorted(set(keywords)):
            try:
                response = await client.get(
                    "https://customsearch.googleapis.com/customsearch/v1",
                    params={"key": api_key, "cx": engine_id, "q": kw, "num": 5},
                )
                response.raise_for_status()
                items = response.json().get("items", [])
            except (httpx.HTTPError, ValueError, TypeError) as exc:
                # Never include request URLs or exception text: they could expose API keys.
                raise ValueError(
                    "Legacy Google Custom Search request failed (possibly inaccessible or discontinued); "
                    "use --serp-file instead."
                ) from None
            for index, item in enumerate(items[:5], start=1):
                if not isinstance(item, dict) or not item.get("link"):
                    continue
                try:
                    results.append(Result(kw, normalize_url(item["link"]), index, "legacy_google"))
                except ValueError:
                    continue
        return results
    finally:
        if own_client:
            await client.aclose()


async def compare_competitors(
    audit: Audit,
    serp: list[Result],
    delay: float = 1.0,
    allow_private: bool = False,
    per_keyword: int = 3,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict]:
    """Compare each target page to a bounded, opted-in sample of external references."""
    if not 1 <= per_keyword <= 5:
        raise ValueError("per_keyword must be between 1 and 5")
    assigned: dict[str, list] = {}
    for page in audit.pages:
        if page.content:
            for keyword in page.content.get("keywords", {}):
                assigned.setdefault(keyword.casefold(), []).append(page)
    ranked: dict[str, list[Result]] = {}
    for result in sorted(serp, key=lambda item: item.rank):
        key = result.keyword.casefold()
        if key not in assigned or same_host(result.url, audit.start_url):
            continue
        group = ranked.setdefault(key, [])
        if len(group) < per_keyword and result.url not in {x.url for x in group}:
            group.append(result)

    output: list[dict] = []
    cache: dict[str, dict | None] = {}
    for keyword, references in ranked.items():
        compared: list[dict] = []
        for result in references:
            if result.url not in cache:
                validate_target(result.url, allow_private)
                cfg = CrawlConfig(
                    start_url=result.url, max_pages=1, max_depth=0, delay=delay,
                    concurrency=1, allow_private=allow_private, timeout=12
                )
                competitor_audit = await Crawler(cfg, transport).crawl()
                analyze_audit(competitor_audit)
                page = next((p for p in competitor_audit.pages if p.content), None)
                cache[result.url] = dict(page.content) if page else None
            details = cache[result.url]
            if details:
                compared.append({
                    "url": result.url, "rank": result.rank, "source": result.source,
                    "word_count": details["word_count"],
                    "h2_count": details["heading_counts"]["h2"],
                    "top_terms": details["top_terms"],
                })

        occurrences = {}
        for reference in compared:
            for term in set(reference["top_terms"][:20]):
                occurrences[term] = occurrences.get(term, 0) + 1
        for page in assigned[keyword]:
            own_terms = set(page.content.get("top_terms", []))
            # A single competitor is too little evidence for a shared topical pattern.
            missing = [
                term for term, frequency in sorted(
                    occurrences.items(), key=lambda item: (-item[1], item[0])
                )
                if frequency >= 2 and term not in own_terms
            ][:12]
            sample_size = len(compared)
            row = {
                "keyword": keyword, "page_url": page.url, "competitors": compared,
                "sample_size": sample_size,
                "median_competitor_words": median(x["word_count"] for x in compared) if compared else None,
                "median_competitor_h2": median(x["h2_count"] for x in compared) if compared else None,
                "potential_topic_gaps": missing,
                "note": (
                    "Directional only: user-provided ranks and content length do not establish ranking causation."
                    if compared else "No accessible reference content; results cannot be compared."
                ),
            }
            output.append(row)
            if compared:
                page.content.setdefault("competitor_gaps", []).append({
                    "keyword": keyword, "compared_pages": sample_size,
                    "potential_topic_gaps": missing,
                    "median_competitor_words": row["median_competitor_words"],
                    "median_competitor_h2": row["median_competitor_h2"],
                })
    return output
