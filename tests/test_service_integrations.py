import httpx
import pytest
pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("cryptography")
pytest.importorskip("dns")

from seo_fixer_service.integrations import validate_integration, read_integration
from seo_fixer_service.webhooks import queue_event, dispatch_pending
from seo_fixer_service.secrets import encrypt_dict


def test_reject_unsafe_shopify_store_and_cross_domain_gsc():
    with pytest.raises(ValueError, match="myshopify"):
        validate_integration("shopify", {"store": "127.0.0.1"}, {
            "access_token": "shop_token"
        }, "https://example.com/")
    with pytest.raises(ValueError, match="hostname"):
        validate_integration("gsc", {"property_url": "https://other.com"},
                             {"access_token": "oauth"}, "https://example.com/")


@pytest.mark.asyncio
async def test_ga4_readonly_bounded_metrics_and_no_token_in_output():
    def responder(req):
        assert req.method == "POST"
        assert req.url.path.endswith("properties/123:runReport")
        return httpx.Response(200, json={"rows": [{
            "dimensionValues": [{"value": "/"}],
            "metricValues": [{"value": "12"}, {"value": "0.45"}]
        }]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(responder)) as client:
        result = await read_integration("ga4", "https://example.com/",
                                        {"property_id": "123"},
                                        {"access_token": "SENSITIVE"}, client)
    assert result["total_sampled_pageviews"] == 12
    assert "SENSITIVE" not in str(result)


@pytest.mark.asyncio
async def test_shopify_graphql_readonly_results():
    def responder(req):
        assert req.method == "POST"
        assert req.url.path.endswith("/graphql.json")
        return httpx.Response(200, json={"data": {
            "products": {"edges": [{"node": {
                "id": "gid://shopify/Product/1", "handle": "x", "title": "X",
                "seo": {"title": None, "description": ""}
            }}]},
            "collections": {"edges": []},
        }})
    async with httpx.AsyncClient(transport=httpx.MockTransport(responder)) as client:
        import seo_fixer_service.integrations as adapters
        # Avoid external DNS in a mocked HTTP client.
        original = adapters.validate_target
        adapters.validate_target = lambda value: None
        try:
            result = await read_integration("shopify", "https://example.com/",
                                            {"store": "sample.myshopify.com"},
                                            {"access_token": "SECRET"}, client)
        finally:
            adapters.validate_target = original
    assert result["products_missing_seo_title"] == 1
    assert result["mode"] == "read_only"
