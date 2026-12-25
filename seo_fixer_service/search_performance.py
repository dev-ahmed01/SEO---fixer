"""Bounded Google Search Console Search Analytics historical snapshots.

Google Search Console API returns the *top* rows, not guaranteed exhaustive
results. Position is impression-weighted average SERP position, not live rank.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta, timezone, datetime
import math
from urllib.parse import quote

import httpx

from seo_fixer.core import normalize_url, same_host

from .integrations import validate_integration

MAX_SYNC_ROWS = 1000

async def fetch_search_rows(
    site_url: str, property_url: str, access_token: str,
    start: date, end: date,
    *, client: httpx.AsyncClient | None = None, max_rows: int = MAX_SYNC_ROWS,
) -> tuple[list[dict], bool]:
    """A bounded, read-only GSC API pull, grouped by date/page/query."""
    validate_integration("gsc", {"property_url": property_url},
                         {"access_token": access_token}, site_url)
    if not 1 <= max_rows <= MAX_SYNC_ROWS:
        raise ValueError("Search sync rows must be between 1 and 1,000")
    latest = datetime.now(timezone.utc).date() - timedelta(days=3)
    if not (start <= end <= latest) or (end - start).days > 30:
        raise ValueError("Use a 1–31 day interval ending at least three days ago")
    endpoint = (
        "https://searchconsole.googleapis.com/webmasters/v3/sites/"
        + quote(property_url, safe="") + "/searchAnalytics/query"
    )
    payload = {
        "startDate": start.isoformat(), "endDate": end.isoformat(),
        "dimensions": ["date", "page", "query"],
        "type": "web",
        "rowLimit": max_rows,
        "startRow": 0,
    }
    owns = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=20, trust_env=False, follow_redirects=False)
    try:
        response = await client.post(
            endpoint, json=payload,
            headers={"Authorization": f"Bearer {access_token}"}
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError):
        raise ValueError("Search Console query failed; check token, property access and quotas") from None
    finally:
        if owns:
            await client.aclose()
    raw = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        raise ValueError("Search Console returned unexpected data")
    output = []
    for item in raw[:max_rows]:
        try:
            keys = item["keys"]
            if not isinstance(keys, list) or len(keys) != 3:
                continue
            day = date.fromisoformat(str(keys[0]))
            url = normalize_url(str(keys[1]))
            query = str(keys[2]).strip()
            clicks = int(item.get("clicks", 0))
            impressions = int(item.get("impressions", 0))
            position = float(item.get("position", 0))
            if (day < start or day > end or
                not same_host(url, site_url) or
                not 1 <= len(query) <= 150 or
                clicks < 0 or impressions < 0 or clicks > impressions or
                impressions == 0 or not math.isfinite(position) or position <= 0):
                continue
        except (TypeError, KeyError, ValueError, OverflowError):
            continue
        output.append({
            "date": day, "url": url, "query": query,
            "clicks": clicks, "impressions": impressions, "position": position,
        })
    # Row-limit hit is only a truncation warning; API may omit other rows regardless.
    return output, len(raw) >= max_rows


def summarize_search_rows(rows: list[dict], keyword: str = "", limit: int = 20) -> dict:
    daily = defaultdict(lambda: {"clicks": 0, "impressions": 0, "position_weight": 0.0})
    queries = defaultdict(lambda: {"clicks": 0, "impressions": 0, "position_weight": 0.0})
    for item in rows:
        query = item["query"]
        if keyword and keyword.casefold() not in query.casefold():
            continue
        for bucket in (daily[item["date"].isoformat()], queries[query]):
            bucket["clicks"] += item["clicks"]
            bucket["impressions"] += item["impressions"]
            bucket["position_weight"] += item["position"] * item["impressions"]
    def present(key, bucket):
        impressions = bucket["impressions"]
        return {
            key[0]: key[1],
            "clicks": bucket["clicks"],
            "impressions": impressions,
            "ctr": round(bucket["clicks"] / impressions, 4) if impressions else None,
            "average_position": round(bucket["position_weight"] / impressions, 2)
            if impressions else None,
        }
    timeline = [
        present(("date", day), value) for day, value in sorted(daily.items())
    ]
    sorted_queries = sorted(queries.items(),
                            key=lambda pair: (-pair[1]["impressions"], pair[0]))
    return {
        "daily": timeline,
        "top_queries": [present(("query", text), value)
                        for text, value in sorted_queries[:limit]],
        "number_of_query_groups": len(queries),
        "data_source": "Google Search Console Search Analytics, web search",
        "coverage": "Top returned query/page/date rows only; not a full-site total.",
        "position_note": "Impression-weighted average position; not a live local/device-specific ranking.",
    }
