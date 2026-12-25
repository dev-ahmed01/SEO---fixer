"""Tenant isolation and RBAC regression tests; no external cloud/IdP calls."""
import os
from datetime import timedelta

import pytest
pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("cryptography")
pytest.importorskip("dns")
from fastapi.testclient import TestClient
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from seo_fixer_service import api
from seo_fixer_service.auth import Principal, get_principal
from seo_fixer_service.db import Base, get_db
from seo_fixer_service.models import APIKey, Membership, now
from seo_fixer_service.worker import claim_job, finish_job
from seo_fixer_service.scheduler import enqueue_due


@pytest.fixture
def ctx(monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setenv("API_KEY_PEPPER", "very-long-test-only-pepper-do-not-use-in-prod-0101")
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(api, "validate_target", lambda url: None)
    monkeypatch.setattr(api, "put_bytes", lambda key, payload: None)
    current = {"actor": Principal("subject-alice", "user")}
    def database():
        with Session() as db:
            yield db
    api.app.dependency_overrides[get_db] = database
    api.app.dependency_overrides[get_principal] = lambda: current["actor"]
    try:
        with TestClient(api.app) as client:
            yield client, Session, current, monkeypatch
    finally:
        api.app.dependency_overrides.clear()
        engine.dispose()


def org(client, name="Agency"):
    res = client.post("/v1/organizations", json={"name": name})
    assert res.status_code == 201, res.text
    return res.json()["id"]


def site(client, oid):
    resp = client.post(f"/v1/organizations/{oid}/sites", json={
        "name": "Example", "url": "https://example.com/",
        "max_pages": 30, "max_depth": 2, "frequency": "daily",
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


def verify(client, oid, site_record, monkeypatch):
    class FakeTXT:
        def __init__(self, content):
            self.strings = [content.encode()]
    monkeypatch.setattr(api.dns.resolver, "resolve", lambda *args, **kwargs: [
        FakeTXT(site_record["verification_value"])
    ])
    r = client.post(f"/v1/organizations/{oid}/sites/{site_record['id']}/verify")
    assert r.status_code == 200, r.text


def test_tenant_exclusion_and_crawl_ownership(ctx):
    client, Session, current, monkeypatch = ctx
    first = org(client, "First Agency")
    site_a = site(client, first)
    assert client.post(f"/v1/organizations/{first}/sites/{site_a['id']}/crawl").status_code == 409
    verify(client, first, site_a, monkeypatch)
    started = client.post(f"/v1/organizations/{first}/sites/{site_a['id']}/crawl")
    assert started.status_code == 202, started.text
    job_id = started.json()["id"]
    current["actor"] = Principal("subject-bob", "user")
    second = org(client, "Second Agency")
    assert client.get(f"/v1/organizations/{first}/sites").status_code == 403
    assert client.get(f"/v1/organizations/{first}/jobs/{job_id}/report").status_code == 403
    assert client.post(f"/v1/organizations/{first}/sites/{site_a['id']}/crawl").status_code == 403
    assert client.patch(f"/v1/organizations/{first}/sites/{site_a['id']}",
                        json={"name": "Hijacked"}).status_code == 403
    assert client.get(f"/v1/organizations/{second}/jobs/{job_id}").status_code == 404
    assert client.get(f"/v1/organizations/{second}/sites").json() == []


def test_role_membership_and_api_key_scope(ctx):
    client, Session, current, monkeypatch = ctx
    oid = org(client)
    resp = client.put(f"/v1/organizations/{oid}/members", json={
        "subject": "subject-bob", "role": "viewer"
    })
    assert resp.status_code == 200
    current["actor"] = Principal("subject-bob", "user")
    assert client.post(f"/v1/organizations/{oid}/sites", json={
        "name": "No", "url": "https://example.com"
    }).status_code == 403
    assert client.put(f"/v1/organizations/{oid}/members", json={
        "subject": "subject-mallory", "role": "editor"
    }).status_code == 403
    current["actor"] = Principal("subject-alice", "user")
    data = client.post(f"/v1/organizations/{oid}/keys", json={
        "name": "Read only", "scopes": ["read"], "expires_in_days": 30
    }).json()
    assert data["key"].startswith("sfk_")
    key_id = data["id"]
    api.app.dependency_overrides.pop(get_principal)
    headers = {"Authorization": "ApiKey " + data["key"]}
    assert client.get(f"/v1/organizations/{oid}/sites", headers=headers).status_code == 200
    assert client.post(f"/v1/organizations/{oid}/sites", headers=headers, json={
        "name": "Denied", "url": "https://example.com"
    }).status_code == 403
    assert client.get(f"/v1/organizations/{oid}/keys", headers=headers).status_code == 403
    # Restore interactive owner to revoke.
    api.app.dependency_overrides[get_principal] = lambda: current["actor"]
    assert client.delete(f"/v1/organizations/{oid}/keys/{key_id}").status_code == 204
    api.app.dependency_overrides.pop(get_principal)
    assert client.get(f"/v1/organizations/{oid}/sites", headers=headers).status_code == 401


def test_job_scheduler_and_import_validate_tenant(ctx):
    client, Session, current, monkeypatch = ctx
    oid = org(client)
    record = site(client, oid)
    verify(client, oid, record, monkeypatch)
    with Session() as db:
        from seo_fixer_service.models import Site
        model = db.get(Site, record["id"])
        model.next_due_at = now() - timedelta(hours=1)
        db.commit()
        assert enqueue_due(db) == 1
        assert enqueue_due(db) == 0
        job = claim_job(db)
        assert job.status == "running" and job.attempts == 1
        finish_job(db, job.id, job.attempts, (
            {"start_url": model.url, "total_pages": 1, "total_issues": 0,
             "pages": [], "issues": []}, f"{oid}/{job.id}", False
        ))
    completed = client.get(f"/v1/organizations/{oid}/jobs/{job.id}")
    assert completed.json()["status"] == "completed"
    bad = client.post(f"/v1/organizations/{oid}/audits/import", json={
        "site_id": record["id"],
        "summary": {"start_url": "https://example.com",
                    "pages": [{"url": "https://other.org/"}], "issues": []}
    })
    assert bad.status_code == 422
    good = client.post(f"/v1/organizations/{oid}/audits/import", json={
        "site_id": record["id"],
        "summary": {"start_url": "https://example.com",
                    "pages": [{"url": "https://example.com/"}],
                    "issues": [{"code": "missing_title", "url": "https://example.com/"}]}
    })
    assert good.status_code == 201, good.text
    job_id = good.json()["id"]
    feedback = client.post(f"/v1/organizations/{oid}/feedback", json={
        "job_id": job_id, "issue_code": "missing_title",
        "url": "https://example.com/", "verdict": "false_positive",
        "note": "Template handles the title",
    })
    assert feedback.status_code == 201
    assert feedback.json()["used_for_training"] is False
    summary = client.get(f"/v1/organizations/{oid}/feedback/summary")
    assert summary.status_code == 200
    assert summary.json()["detectors"][0]["counts"]["false_positive"] == 1


def test_integration_secrets_and_webhook_secrets_not_exposed(ctx):
    client, _, current, monkeypatch = ctx
    oid = org(client)
    record = site(client, oid)
    verify(client, oid, record, monkeypatch)
    r = client.post(f"/v1/organizations/{oid}/integrations", json={
        "site_id": record["id"], "provider": "wordpress",
        "config": {}, "credentials": {
            "username": "editor", "application_password": "SECRET_PASSWORD"
        }
    })
    assert r.status_code == 201, r.text
    listed = client.get(f"/v1/organizations/{oid}/integrations")
    assert "SECRET_PASSWORD" not in listed.text
    w = client.post(f"/v1/organizations/{oid}/webhooks", json={
        "endpoint": "https://hooks.zapier.com/hooks/catch/12345/",
        "events": ["crawl.completed"]
    })
    assert w.status_code == 201, w.text
    assert w.json()["signing_secret"]
    assert "signing_secret" not in client.get(f"/v1/organizations/{oid}/webhooks").text



def test_integration_change_event_is_queued_without_publishing(ctx):
    import seo_fixer_service.api as endpoints
    from seo_fixer_service.models import Delivery
    client, Session, current, monkeypatch = ctx
    oid = org(client)
    record = site(client, oid)
    verify(client, oid, record, monkeypatch)
    saved = client.post(f"/v1/organizations/{oid}/integrations", json={
        "site_id": record["id"], "provider": "wordpress",
        "config": {}, "credentials": {}
    })
    assert saved.status_code == 201, saved.text
    hook = client.post(f"/v1/organizations/{oid}/webhooks", json={
        "endpoint": "https://hooks.zapier.com/hooks/catch/abc/",
        "events": ["integration.changed"]
    })
    assert hook.status_code == 201
    latest = {"size": 10}
    async def fake_sync(provider, site_url, config, credentials):
        return {"provider": "wordpress", "products_sampled": latest["size"], "mode": "read_only"}
    monkeypatch.setattr(endpoints, "read_integration", fake_sync)
    url = f"/v1/organizations/{oid}/integrations/{saved.json()['id']}/sync"
    assert client.post(url).status_code == 200
    latest["size"] = 11
    result = client.post(url)
    assert result.status_code == 200, result.text
    assert result.json()["changes_since_last_sample"]["products_sampled"]["previous"] == 10
    with Session() as db:
        events = db.query(Delivery).all()
        assert len(events) == 1
        assert events[0].event == "integration.changed"



def test_tenant_scoped_search_console_history_and_repeatable_sync(ctx):
    from datetime import datetime, timedelta, timezone
    import seo_fixer_service.api as endpoints
    client, Session, current, monkeypatch = ctx
    oid = org(client, "Search Performance Team")
    record = site(client, oid)
    verify(client, oid, record, monkeypatch)
    integration = client.post(f"/v1/organizations/{oid}/integrations", json={
        "site_id": record["id"], "provider": "gsc",
        "config": {"property_url": "sc-domain:example.com"},
        "credentials": {"access_token": "AUTHORIZED_READ_ONLY"},
    })
    assert integration.status_code == 201, integration.text
    day = datetime.now(timezone.utc).date() - timedelta(days=5)
    calls = []
    async def mock_pull(site_url, property_url, access_token, start, end):
        calls.append((site_url, property_url, start, end))
        return [{
            "date": day, "url": "https://example.com/offices",
            "query": "office spaces", "clicks": 12,
            "impressions": 150, "position": 4.5,
        }], False
    monkeypatch.setattr(endpoints, "fetch_search_rows", mock_pull)
    sync_url = f"/v1/organizations/{oid}/sites/{record['id']}/search-performance/sync"
    one = client.post(sync_url)
    assert one.status_code == 200, one.text
    assert one.json()["synced_rows"] == 1
    assert client.post(sync_url).status_code == 200  # idempotent upsert
    lookup = client.get(f"/v1/organizations/{oid}/sites/{record['id']}/search-performance")
    assert lookup.status_code == 200, lookup.text
    data = lookup.json()
    assert data["rows_considered"] == 1
    assert data["top_queries"][0]["average_position"] == 4.5
    assert "not a live" in data["position_note"]
    filter_result = client.get(
        f"/v1/organizations/{oid}/sites/{record['id']}/search-performance?keyword=not-present"
    ).json()
    assert filter_result["top_queries"] == []
    current["actor"] = Principal("another-subject", "user")
    other = org(client, "Competitor Team")
    assert client.post(sync_url).status_code == 403
    assert client.get(f"/v1/organizations/{oid}/sites/{record['id']}/search-performance").status_code == 403
    assert client.get(f"/v1/organizations/{other}/sites/{record['id']}/search-performance").status_code == 404
