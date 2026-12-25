from datetime import datetime, timedelta, timezone

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("fastapi")

from seo_fixer_service.search_performance import fetch_search_rows, summarize_search_rows


@pytest.mark.asyncio
async def test_gsc_fetch_uses_official_query_dimensions_and_filters_cross_site():
    day = (datetime.now(timezone.utc).date() - timedelta(days=5))
    request_seen = []
    def responder(request):
        data = __import__("json").loads(request.content)
        request_seen.append(data)
        return httpx.Response(200, json={"rows": [
            {"keys": [day.isoformat(), "https://example.com/page", "managed office"],
             "clicks": 3, "impressions": 50, "position": 7.5},
            {"keys": [day.isoformat(), "https://other.example/private", "injected"],
             "clicks": 9, "impressions": 10, "position": 1.0},
        ]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(responder)) as client:
        rows, truncated = await fetch_search_rows(
            "https://example.com/", "sc-domain:example.com", "TOKEN",
            day - timedelta(days=1), day,
            client=client, max_rows=10
        )
    assert len(rows) == 1
    assert rows[0]["query"] == "managed office"
    assert truncated is False
    assert request_seen[0]["dimensions"] == ["date", "page", "query"]
    assert request_seen[0]["type"] == "web"


def test_gsc_impression_weighted_average_and_ctr():
    day = datetime.now(timezone.utc).date()-timedelta(days=5)
    rows = [
        {"date":day,"url":"https://example.com/a","query":"coworking",
         "clicks":10,"impressions":100,"position":2.0},
        {"date":day,"url":"https://example.com/b","query":"coworking",
         "clicks":2,"impressions":20,"position":12.0},
        {"date":day,"url":"https://example.com/c","query":"virtual office",
         "clicks":0,"impressions":30,"position":5.0},
    ]
    summary = summarize_search_rows(rows, "coworking")
    assert summary["daily"][0]["clicks"] == 12
    assert summary["daily"][0]["ctr"] == 0.1
    assert summary["daily"][0]["average_position"] == 3.67
    assert summary["top_queries"][0]["query"] == "coworking"
    assert "not a live" in summary["position_note"]


@pytest.mark.asyncio
async def test_gsc_refuses_recent_provisional_dates():
    today = datetime.now(timezone.utc).date()
    with pytest.raises(ValueError, match="three days"):
        await fetch_search_rows(
            "https://example.com/", "sc-domain:example.com",
            "TOKEN", today - timedelta(days=2), today,
        )
