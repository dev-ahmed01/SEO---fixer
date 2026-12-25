"""Narrow, read-only CMS and Google analytics adapters.

Tokens are supplied through the integration configuration API and encrypted at rest.
Production OAuth installation/token refresh and data retention remain separate work.
"""
from __future__ import annotations
from datetime import date, timedelta
from urllib.parse import quote, urljoin, urlsplit
import re

import httpx
from defusedxml import ElementTree

from seo_fixer.core import normalize_url, same_host, validate_target

PROVIDERS = {"wordpress", "shopify", "ga4", "gsc"}

def validate_integration(provider: str, config: dict, credentials: dict, site_url: str) -> dict:
    if provider not in PROVIDERS:
        raise ValueError("Provider must be wordpress, shopify, ga4 or gsc")
    safe = {}
    if provider == "wordpress":
        # Public posts API by default. Application passwords are for authorized read-only accounts.
        if credentials and set(credentials) - {"username", "application_password"}:
            raise ValueError("Unexpected WordPress credential keys")
        if credentials and not all(credentials.get(k) for k in ("username", "application_password")):
            raise ValueError("WordPress credentials require username and application_password")
    if provider == "shopify":
        shop = str(config.get("store", "")).lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}\.myshopify\.com", shop):
            raise ValueError("Shopify store must be a *.myshopify.com domain")
        if not credentials.get("access_token") or set(credentials) != {"access_token"}:
            raise ValueError("Shopify requires a read-only access_token")
        safe["store"] = shop
    if provider == "ga4":
        prop = str(config.get("property_id", ""))
        if not re.fullmatch(r"\d{1,25}", prop):
            raise ValueError("GA4 requires numeric property_id")
        if set(credentials) != {"access_token"} or not credentials["access_token"]:
            raise ValueError("GA4 requires delegated access_token")
        safe["property_id"] = prop
    if provider == "gsc":
        property_url = str(config.get("property_url", ""))
        own_host = urlsplit(site_url).hostname
        if property_url.startswith("sc-domain:"):
            domain = property_url[10:].lower()
            if domain != own_host:
                raise ValueError("GSC domain property must match verified site's host")
        else:
            normalized = normalize_url(property_url)
            if not same_host(normalized, site_url):
                raise ValueError("GSC property must share the verified site's hostname")
        if set(credentials) != {"access_token"} or not credentials["access_token"]:
            raise ValueError("GSC requires delegated access_token")
        safe["property_url"] = property_url
    return safe

async def read_integration(provider: str, site_url: str, config: dict, credentials: dict,
                           client: httpx.AsyncClient | None = None) -> dict:
    """Fetch a small sample. Never mutate CMS content or store full analytics rows."""
    validate_integration(provider, config, credentials, site_url)
    own = client is None
    if own:
        client = httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False)
    try:
        if provider == "wordpress":
            validate_target(site_url)
            endpoint = urljoin(site_url, "/wp-json/wp/v2/posts")
            kwargs = {"params": {"per_page": 20, "_fields": "id,slug,modified,link,status"}}
            if credentials:
                kwargs["auth"] = (credentials["username"], credentials["application_password"])
            r = await client.get(endpoint, **kwargs)
            r.raise_for_status()
            payload = r.json()
            if not isinstance(payload, list):
                raise ValueError("WordPress response was not a list")
            return {
                "provider": provider, "sample_size": min(20, len(payload)),
                "posts": [{"id": str(v.get("id"))[:50], "slug": str(v.get("slug", ""))[:150],
                           "modified": str(v.get("modified", ""))[:50]}
                          for v in payload[:20] if isinstance(v, dict)],
                "mode": "read_only",
            }
        if provider == "shopify":
            shop = config["store"]
            validate_target(f"https://{shop}/")
            endpoint = f"https://{shop}/admin/api/2026-10/graphql.json"
            query = """query SEOFixerRead {
              products(first: 20) { edges { node { id handle title productType
                updatedAt seo { title description } } } }
              collections(first: 20) { edges { node { id handle title updatedAt } } }
            }"""
            r = await client.post(endpoint, json={"query": query},
                                  headers={"X-Shopify-Access-Token": credentials["access_token"]})
            r.raise_for_status()
            payload = r.json()
            if payload.get("errors"):
                raise ValueError("Shopify GraphQL returned errors; check read_products scope")
            data = payload.get("data", {})
            products = [v["node"] for v in data.get("products", {}).get("edges", [])]
            collections = [v["node"] for v in data.get("collections", {}).get("edges", [])]
            return {
                "provider": provider, "products_sampled": len(products),
                "collections_sampled": len(collections),
                "products_missing_seo_title": sum(not (p.get("seo") or {}).get("title") for p in products),
                "products_missing_seo_description": sum(not (p.get("seo") or {}).get("description") for p in products),
                "product_handles": [str(p.get("handle", ""))[:100] for p in products[:20]],
                "mode": "read_only",
            }
        if provider == "ga4":
            endpoint = (
                f"https://analyticsdata.googleapis.com/v1beta/properties/"
                f"{config['property_id']}:runReport"
            )
            request = {
                "dateRanges": [{"startDate": "28daysAgo", "endDate": "yesterday"}],
                "dimensions": [{"name": "pagePath"}],
                "metrics": [{"name": "screenPageViews"}, {"name": "bounceRate"}],
                "limit": "20",
            }
            r = await client.post(endpoint, json=request, headers={
                "Authorization": f"Bearer {credentials['access_token']}"
            })
            r.raise_for_status()
            rows = r.json().get("rows", [])[:20]
            return {
                "provider": provider, "pages_sampled": len(rows),
                "total_sampled_pageviews": sum(int(row.get("metricValues", [{}])[0].get("value", 0))
                                               for row in rows),
                "mode": "read_only", "caveat": "Partial GA4 sample, not all sessions or SEO traffic.",
            }
        if provider == "gsc":
            prop = config["property_url"]
            endpoint = (
                "https://searchconsole.googleapis.com/webmasters/v3/sites/"
                + quote(prop, safe="") + "/searchAnalytics/query"
            )
            end = date.today() - timedelta(days=3)
            start = end - timedelta(days=27)
            request = {"startDate": start.isoformat(), "endDate": end.isoformat(),
                       "dimensions": ["page", "query"], "rowLimit": 20}
            r = await client.post(endpoint, json=request, headers={
                "Authorization": f"Bearer {credentials['access_token']}"
            })
            r.raise_for_status()
            rows = r.json().get("rows", [])[:20]
            return {
                "provider": provider, "rows_sampled": len(rows),
                "sampled_clicks": sum(float(row.get("clicks", 0)) for row in rows),
                "sampled_impressions": sum(float(row.get("impressions", 0)) for row in rows),
                "mode": "read_only",
                "caveat": "GSC position is an average and sampled query data is not live SERP rank tracking.",
            }
        raise ValueError("Unknown provider")
    except (httpx.HTTPError, KeyError, TypeError) as exc:
        # Avoid leaking request headers, tokens, or sensitive third-party responses.
        raise ValueError(f"{provider} integration could not be read; review access and quotas") from None
    finally:
        if own:
            await client.aclose()
