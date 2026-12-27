"""PageSpeed Insights v5 adapter: Lighthouse lab measurements and optional CrUX field data."""
from __future__ import annotations

import asyncio
from typing import Any

import httpx

from seo_fixer.foundation.core import validate_target

ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
AUDIT_IDS = {
    "largest-contentful-paint": "lab_lcp_ms",
    "cumulative-layout-shift": "lab_cls",
    "total-blocking-time": "lab_tbt_ms",
    "first-contentful-paint": "lab_fcp_ms",
    "speed-index": "lab_speed_index_ms",
}
FIELD_IDS = {
    "LARGEST_CONTENTFUL_PAINT_MS": "field_lcp_ms",
    "INTERACTION_TO_NEXT_PAINT": "field_inp_ms",
    "CUMULATIVE_LAYOUT_SHIFT_SCORE": "field_cls",
}


def parse_pagespeed(data: dict, url: str, strategy: str) -> dict:
    lighthouse = data.get("lighthouseResult") or {}
    audits = lighthouse.get("audits") or {}
    categories = lighthouse.get("categories") or {}
    perf = (categories.get("performance") or {}).get("score")
    field_data = data.get("loadingExperience") or {}
    metrics = field_data.get("metrics") or {}
    origin_fallback = False
    if not metrics:
        field_data = data.get("originLoadingExperience") or {}
        metrics = field_data.get("metrics") or {}
        origin_fallback = bool(metrics)
    result: dict[str, Any] = {
        "url": url, "strategy": strategy,
        "lab_score": round(perf * 100) if isinstance(perf, (int, float)) else None,
        "field_data_source": "origin" if origin_fallback else ("url" if metrics else "none"),
        "field_overall_category": field_data.get("overall_category"),
        "lighthouse_version": lighthouse.get("lighthouseVersion"),
        "opportunities": [], "error": "",
    }
    for audit_id, field in AUDIT_IDS.items():
        item = audits.get(audit_id) or {}
        result[field] = item.get("numericValue")
    for field_id, name in FIELD_IDS.items():
        metric = metrics.get(field_id) or {}
        percentile = (metric.get("percentile") if isinstance(metric, dict) else None)
        result[name] = (round(percentile / 100, 3) if name == "field_cls" and isinstance(percentile, (int, float)) else percentile)
    # Useful *failed* Lighthouse audits, not a fabricated list of guaranteed fixes.
    actionable = {
        "render-blocking-resources", "unminified-css", "unminified-javascript",
        "uses-optimized-images", "modern-image-formats", "uses-text-compression",
        "unused-javascript", "unused-css-rules", "offscreen-images",
        "server-response-time", "font-display", "total-byte-weight",
    }
    for key in actionable:
        item = audits.get(key) or {}
        score = item.get("score")
        if isinstance(score, (float, int)) and score < .9:
            result["opportunities"].append({
                "id": key, "title": str(item.get("title", key))[:180],
                "score": score, "display_value": str(item.get("displayValue", ""))[:100],
            })
    result["opportunities"].sort(key=lambda x: x["score"])
    result["opportunities"] = result["opportunities"][:15]
    return result


async def pagespeed_for_pages(
    urls: list[str],
    strategy: str = "mobile",
    api_key: str = "",
    limit: int = 3,
    delay: float = 1.5,
    client: httpx.AsyncClient | None = None,
    allow_private: bool = False,
) -> list[dict]:
    if strategy not in {"mobile", "desktop", "both"}:
        raise ValueError("PageSpeed strategy must be mobile, desktop, or both")
    if not 0 <= limit <= 25:
        raise ValueError("PageSpeed maximum must be 0–25")
    if delay < 0:
        raise ValueError("PageSpeed delay cannot be negative")
    owns_client = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=60, trust_env=False)
    outcomes: list[dict] = []
    try:
        for url in list(dict.fromkeys(urls))[:limit]:
            validate_target(url, allow_private)
            for device in (("mobile", "desktop") if strategy == "both" else (strategy,)):
                params = {"url": url, "strategy": device, "category": "performance"}
                if api_key:
                    params["key"] = api_key
                try:
                    response = await client.get(ENDPOINT, params=params)
                    response.raise_for_status()
                    data = response.json()
                    outcomes.append(parse_pagespeed(data, url, device))
                except (httpx.HTTPError, ValueError, TypeError):
                    outcomes.append({
                        "url": url, "strategy": device, "lab_score": None,
                        "field_data_source": "none", "opportunities": [],
                        "error": "PageSpeed API unavailable or returned invalid data; verify access and quota.",
                    })
                if delay:
                    await asyncio.sleep(delay)
    finally:
        if owns_client:
            await client.aclose()
    return outcomes


def performance_issues(results: list[dict]) -> list[dict]:
    issues = []
    for item in results:
        if item.get("error"):
            issues.append({"code": "pagespeed_unavailable", "severity": "info",
                           "url": item["url"], "message": item["error"],
                           "evidence": item["strategy"]})
            continue
        score = item.get("lab_score")
        if score is not None and score < 50:
            issues.append({"code": "low_lab_performance", "severity": "medium",
                           "url": item["url"], "message": "Lighthouse lab performance score below 50.",
                           "evidence": f"{item['strategy']}: {score}/100"})
        for name, threshold in (("field_lcp_ms", 2500), ("field_inp_ms", 200), ("field_cls", .1)):
            value = item.get(name)
            if isinstance(value, (int, float)) and value > threshold:
                issues.append({"code": "field_vital_needs_review", "severity": "medium",
                               "url": item["url"], "message": f"Field {name} exceeds good threshold.",
                               "evidence": f"{item['strategy']}: {value} (source: {item.get('field_data_source')})"})
    return issues
