"""FastAPI multi-tenant service. OIDC auth and tenant checks precede every resource access."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import secrets
from urllib.parse import urlsplit

import dns.resolver
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from seo_fixer.core import normalize_url, same_host, validate_target

from .auth import Principal, api_key_digest, get_principal, mint_api_key, require_org, user_only
from .db import get_db
from .integrations import read_integration, validate_integration
from .search_performance import fetch_search_rows, summarize_search_rows
from .models import (APIKey, CrawlJob, Feedback, Integration, Membership, Organization,
                     Site, Webhook, SearchMetric, now)
from .schemas import (AuditImport, FeedbackCreate, IntegrationCreate, KeyCreate,
                      MemberPut, OrganizationCreate, SiteCreate, SiteUpdate, WebhookCreate)
from .secrets import encrypt_dict, decrypt_dict
from .storage import get_bytes, put_bytes
from .webhooks import EVENTS, queue_event

app = FastAPI(
    title="SEO Fixer API", version="0.5.0",
    description="Tenant-isolated audit management. No automatic CMS publishing.",
)
origins = [v.strip() for v in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",") if v.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=origins, allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

def org_access(db: Session, actor: Principal, org_id: str,
               role="viewer", scope="read") -> None:
    require_org(db, actor, org_id, role, scope)

def site_or_404(db: Session, org_id: str, site_id: str) -> Site:
    site = db.scalar(select(Site).where(Site.id == site_id, Site.organization_id == org_id))
    if not site:
        raise HTTPException(404, "Site not found")
    return site

def job_or_404(db: Session, org_id: str, job_id: str) -> CrawlJob:
    job = db.scalar(select(CrawlJob).where(
        CrawlJob.id == job_id, CrawlJob.organization_id == org_id
    ))
    if not job:
        raise HTTPException(404, "Crawl job not found")
    return job

def site_data(site: Site) -> dict:
    return {
        "id": site.id, "organization_id": site.organization_id, "name": site.name,
        "url": site.url, "verified": verified(site),
        "verification_name": "_seo-fixer-verification." + urlsplit(site.url).hostname,
        "verification_value": "seo-fixer-verification=" + site.verification_token,
        "max_pages": site.max_pages, "max_depth": site.max_depth,
        "frequency": site.frequency, "sitemap_mode": site.sitemap_mode,
        "keywords": site.keywords or [], "competitors": site.competitors or [],
        "next_due_at": site.next_due_at,
    }

def job_data(job: CrawlJob) -> dict:
    return {
        "id": job.id, "organization_id": job.organization_id, "site_id": job.site_id,
        "status": job.status, "trigger": job.trigger, "origin": job.origin,
        "attempts": job.attempts, "created_at": job.created_at,
        "started_at": job.started_at, "finished_at": job.finished_at,
        "error": job.error,
        "total_pages": (job.summary or {}).get("total_pages"),
        "total_issues": (job.summary or {}).get("total_issues"),
    }

def verified(site: Site) -> bool:
    if not site.verified_at:
        return False
    dt = site.verified_at
    if dt.tzinfo is None:
        from datetime import timezone
        dt = dt.replace(tzinfo=timezone.utc)
    return dt > now() - timedelta(days=30)

def _new_job(db: Session, site: Site, trigger: str) -> CrawlJob:
    if not verified(site):
        raise HTTPException(409, "Verify DNS ownership before crawling (verification expires after 30 days)")
    active = db.scalar(select(CrawlJob).where(
        CrawlJob.organization_id == site.organization_id, CrawlJob.site_id == site.id,
        CrawlJob.status.in_(["queued", "running"]),
    ).limit(1))
    if active:
        raise HTTPException(409, "A crawl is already queued or running for this site")
    job = CrawlJob(organization_id=site.organization_id, site_id=site.id,
                   trigger=trigger, status="queued", origin="crawler")
    db.add(job)
    db.commit()
    db.refresh(job)
    return job

@app.get("/healthz")
def health():
    return {"ok": True}

@app.get("/readyz")
def ready(db: Session = Depends(get_db)):
    from sqlalchemy import text
    db.execute(text("SELECT id FROM organizations LIMIT 1"))
    return {"ready": True}

@app.get("/v1/me")
def me(actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    memberships = db.scalars(select(Membership).where(
        Membership.user_sub == actor.sub
    )).all() if actor.kind == "user" else []
    return {"subject": actor.sub, "identity_type": actor.kind,
            "organizations": [{"id": m.organization_id, "role": m.role}
                              for m in memberships]}

@app.post("/v1/organizations", status_code=201)
def create_organization(body: OrganizationCreate, actor: Principal = Depends(get_principal),
                        db: Session = Depends(get_db)):
    user_only(actor)
    org = Organization(name=body.name.strip())
    db.add(org)
    db.flush()
    db.add(Membership(organization_id=org.id, user_sub=actor.sub, role="owner"))
    db.commit()
    return {"id": org.id, "name": org.name, "role": "owner"}

@app.get("/v1/organizations")
def organizations(actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    user_only(actor)
    members = db.scalars(select(Membership).where(
        Membership.user_sub == actor.sub
    )).all()
    return [{"id": m.organization_id,
             "name": db.get(Organization, m.organization_id).name,
             "role": m.role} for m in members]

@app.get("/v1/organizations/{org_id}/members")
def members(org_id: str, actor: Principal = Depends(get_principal),
            db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    return [{"subject": m.user_sub, "role": m.role}
            for m in db.scalars(select(Membership).where(Membership.organization_id == org_id))]

@app.put("/v1/organizations/{org_id}/members")
def add_member(org_id: str, body: MemberPut,
               actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "owner")
    user_only(actor)
    member = db.get(Membership, (org_id, body.subject))
    if member:
        if member.role == "owner":
            raise HTTPException(409, "Cannot change organization owner")
        member.role = body.role
    else:
        db.add(Membership(organization_id=org_id, user_sub=body.subject, role=body.role))
    db.commit()
    return {"subject": body.subject, "role": body.role}

@app.post("/v1/organizations/{org_id}/keys", status_code=201)
def create_key(org_id: str, body: KeyCreate, actor: Principal = Depends(get_principal),
               db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    user_only(actor)
    raw = mint_api_key()
    record = APIKey(
        organization_id=org_id, name=body.name, digest=api_key_digest(raw),
        prefix=raw[:12], scopes=sorted(set(body.scopes)), created_by=actor.sub,
        expires_at=now() + timedelta(days=body.expires_in_days),
    )
    db.add(record)
    db.commit()
    return {"id": record.id, "name": record.name, "key": raw, "scopes": record.scopes,
            "expires_at": record.expires_at, "warning": "Store this key now; it will not be shown again."}

@app.get("/v1/organizations/{org_id}/keys")
def list_keys(org_id: str, actor: Principal = Depends(get_principal),
              db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    return [{"id": k.id, "name": k.name, "prefix": k.prefix,
             "scopes": k.scopes, "expires_at": k.expires_at,
             "revoked": bool(k.revoked_at)}
            for k in db.scalars(select(APIKey).where(APIKey.organization_id == org_id))]

@app.delete("/v1/organizations/{org_id}/keys/{key_id}", status_code=204)
def revoke_key(org_id: str, key_id: str,
               actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    key = db.scalar(select(APIKey).where(
        APIKey.organization_id == org_id, APIKey.id == key_id
    ))
    if not key:
        raise HTTPException(404, "Key not found")
    key.revoked_at = now()
    db.commit()
    return Response(status_code=204)

@app.post("/v1/organizations/{org_id}/sites", status_code=201)
def create_site(org_id: str, body: SiteCreate, actor: Principal = Depends(get_principal),
                db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "editor", "crawl")
    url = normalize_url(body.url)
    if urlsplit(url).scheme != "https":
        raise HTTPException(422, "Production sites must use HTTPS")
    try:
        validate_target(url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    site = Site(
        organization_id=org_id, name=body.name, url=url,
        verification_token=secrets.token_urlsafe(24),
        max_pages=body.max_pages, max_depth=body.max_depth,
        frequency=body.frequency, sitemap_mode=body.sitemap_mode,
    )
    db.add(site)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This site is already registered in the organization") from None
    db.refresh(site)
    return site_data(site)

@app.get("/v1/organizations/{org_id}/sites")
def sites(org_id: str, actor: Principal = Depends(get_principal),
          db: Session = Depends(get_db)):
    org_access(db, actor, org_id)
    return [site_data(s) for s in db.scalars(
        select(Site).where(Site.organization_id == org_id).order_by(Site.created_at.desc())
    )]

@app.patch("/v1/organizations/{org_id}/sites/{site_id}")
def update_site(org_id: str, site_id: str, body: SiteUpdate,
                actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "editor", "crawl")
    site = site_or_404(db, org_id, site_id)
    data = body.model_dump(exclude_none=True)
    if "keywords" in data:
        values = [x.strip() for x in data["keywords"]]
        if any(not 1 <= len(x) <= 120 for x in values):
            raise HTTPException(422, "Keywords must be 1–120 characters")
        data["keywords"] = list(dict.fromkeys(values))
    if "competitors" in data:
        competitors = []
        for item in data["competitors"]:
            try:
                url = normalize_url(item)
                validate_target(url)
            except ValueError:
                raise HTTPException(422, "Invalid public competitor URL") from None
            competitors.append(url)
        data["competitors"] = list(dict.fromkeys(competitors))
    for key, value in data.items():
        setattr(site, key, value)
    if site.frequency == "manual":
        site.next_due_at = None
    elif site.next_due_at is None:
        site.next_due_at = now() + timedelta(days=1 if site.frequency == "daily" else 7)
    db.commit()
    return site_data(site)

@app.post("/v1/organizations/{org_id}/sites/{site_id}/verify")
def verify_site(org_id: str, site_id: str, actor: Principal = Depends(get_principal),
                db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    site = site_or_404(db, org_id, site_id)
    host = urlsplit(site.url).hostname
    query = f"_seo-fixer-verification.{host}"
    expected = "seo-fixer-verification=" + site.verification_token
    try:
        values = dns.resolver.resolve(query, "TXT", lifetime=6)
        present = {"".join(part.decode("utf-8") for part in answer.strings)
                   for answer in values}
    except (dns.exception.DNSException, UnicodeError):
        raise HTTPException(409, "DNS verification record is missing or cannot be reached") from None
    if expected not in present:
        raise HTTPException(409, "DNS ownership verification record does not match")
    site.verified_at = now()
    if site.frequency != "manual" and site.next_due_at is None:
        site.next_due_at = now() + timedelta(days=1 if site.frequency == "daily" else 7)
    db.commit()
    return {"verified": True, "verified_at": site.verified_at}

@app.post("/v1/organizations/{org_id}/sites/{site_id}/crawl", status_code=202)
def trigger_crawl(org_id: str, site_id: str,
                  actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "editor", "crawl")
    job = _new_job(db, site_or_404(db, org_id, site_id), "manual")
    return job_data(job)

@app.get("/v1/organizations/{org_id}/jobs")
def list_jobs(org_id: str, site_id: str | None = None, limit: int = Query(default=40, ge=1, le=100),
              actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    org_access(db, actor, org_id)
    statement = select(CrawlJob).where(CrawlJob.organization_id == org_id)
    if site_id:
        site_or_404(db, org_id, site_id)
        statement = statement.where(CrawlJob.site_id == site_id)
    rows = db.scalars(statement.order_by(CrawlJob.created_at.desc()).limit(limit)).all()
    return [job_data(job) for job in rows]

@app.get("/v1/organizations/{org_id}/jobs/{job_id}")
def get_job(org_id: str, job_id: str, actor: Principal = Depends(get_principal),
            db: Session = Depends(get_db)):
    org_access(db, actor, org_id)
    return job_data(job_or_404(db, org_id, job_id))

@app.get("/v1/organizations/{org_id}/jobs/{job_id}/report")
def get_report(org_id: str, job_id: str, actor: Principal = Depends(get_principal),
               db: Session = Depends(get_db)):
    org_access(db, actor, org_id)
    job = job_or_404(db, org_id, job_id)
    if job.status != "completed" or not job.summary:
        raise HTTPException(409, "Report is not available")
    return job.summary

@app.get("/v1/organizations/{org_id}/jobs/{job_id}/artifact/{filename}")
def get_artifact(org_id: str, job_id: str, filename: str,
                 actor: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    org_access(db, actor, org_id)
    job = job_or_404(db, org_id, job_id)
    if job.status != "completed" or not job.artifact_prefix:
        raise HTTPException(409, "Artifact is not available")
    allowed = {
        "summary.json", "report.md", "pages.csv", "issues.csv", "content.csv",
        "graph.json", "performance.json", "mobile.json", "fix_proposals.json",
        "competitor_gaps.csv", "performance.csv", "mobile.csv",
    }
    if filename not in allowed:
        raise HTTPException(404, "Artifact not found")
    try:
        data = get_bytes(f"{job.artifact_prefix}/{filename}")
    except (FileNotFoundError, KeyError):
        raise HTTPException(404, "Artifact not found") from None
    media = ("text/csv" if filename.endswith(".csv") else
             "text/markdown" if filename.endswith(".md") else "application/json")
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})

@app.post("/v1/organizations/{org_id}/audits/import", status_code=201)
async def import_audit(org_id: str, request: Request,
                       actor: Principal = Depends(get_principal),
                       db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "editor", "crawl")
    body = await request.body()
    if len(body) > 2_000_000:
        raise HTTPException(413, "Imported report exceeds 2MB")
    try:
        data = AuditImport.model_validate_json(body)
    except Exception:
        raise HTTPException(422, "Invalid external audit payload") from None
    site = site_or_404(db, org_id, data.site_id)
    if not verified(site):
        raise HTTPException(409, "Site must be ownership-verified")
    summary = data.summary
    pages = summary.get("pages", [])
    issues = summary.get("issues", [])
    if not isinstance(pages, list) or not isinstance(issues, list):
        raise HTTPException(422, "External audit pages and issues must be arrays")
    if len(pages) > 500 or len(issues) > 4000:
        raise HTTPException(422, "Imported audit exceeds page or issue limits")
    try:
        start = normalize_url(str(summary.get("start_url", "")))
        if not same_host(start, site.url):
            raise ValueError("wrong domain")
        for page in pages:
            if not isinstance(page, dict) or not isinstance(page.get("url"), str):
                raise ValueError("invalid page shape")
            if not same_host(normalize_url(page["url"]), site.url):
                raise ValueError("page outside verified host")
        for item in issues:
            if not isinstance(item, dict) or not isinstance(item.get("code"), str) or not isinstance(item.get("url"), str):
                raise ValueError("invalid issue shape")
            if not same_host(normalize_url(item["url"]), site.url):
                raise ValueError("issue outside verified host")
    except (ValueError, TypeError):
        raise HTTPException(422, "Imported audit URLs must belong to the verified site") from None
    safe_summary = {
        "start_url": site.url, "total_pages": len(pages), "total_issues": len(issues),
        "pages": pages, "issues": issues, "source": "external",
    }
    job = CrawlJob(organization_id=org_id, site_id=site.id, status="completed",
                   trigger="external", origin="external", finished_at=now(), summary=safe_summary)
    db.add(job)
    db.flush()
    key = f"{org_id}/{job.id}/summary.json"
    put_bytes(key, json.dumps(safe_summary).encode())
    job.artifact_prefix = f"{org_id}/{job.id}"
    db.commit()
    return job_data(job)

@app.post("/v1/organizations/{org_id}/integrations", status_code=201)
def add_integration(org_id: str, body: IntegrationCreate,
                    actor: Principal = Depends(get_principal),
                    db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin", "integrations")
    site = site_or_404(db, org_id, body.site_id)
    if not verified(site):
        raise HTTPException(409, "Verified site required")
    try:
        config = validate_integration(body.provider, body.config, body.credentials, site.url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    row = Integration(organization_id=org_id, site_id=site.id,
                      provider=body.provider, config=config,
                      encrypted_credentials=encrypt_dict(body.credentials))
    db.add(row)
    db.commit()
    return {"id": row.id, "provider": row.provider, "site_id": row.site_id,
            "config": row.config, "mode": "read_only"}

@app.get("/v1/organizations/{org_id}/integrations")
def integrations(org_id: str, actor: Principal = Depends(get_principal),
                 db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "viewer")
    return [{"id": row.id, "provider": row.provider, "site_id": row.site_id,
             "config": row.config, "last_summary": row.last_summary,
             "last_synced_at": row.last_synced_at, "mode": "read_only"}
            for row in db.scalars(select(Integration).where(Integration.organization_id == org_id))]

@app.post("/v1/organizations/{org_id}/integrations/{integration_id}/sync")
async def sync_integration(org_id: str, integration_id: str,
                           actor: Principal = Depends(get_principal),
                           db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin", "integrations")
    row = db.scalar(select(Integration).where(
        Integration.organization_id == org_id, Integration.id == integration_id
    ))
    if not row:
        raise HTTPException(404, "Integration not found")
    site = site_or_404(db, org_id, row.site_id)
    if not verified(site):
        raise HTTPException(409, "Site ownership verification has expired")
    try:
        outcome = await read_integration(row.provider, site.url, row.config,
                                         decrypt_dict(row.encrypted_credentials))
    except ValueError as exc:
        raise HTTPException(502, str(exc)) from None
    previous = row.last_summary or {}
    comparable = (
        "products_sampled", "collections_sampled", "products_missing_seo_title",
        "products_missing_seo_description", "sampled_clicks",
        "sampled_impressions", "total_sampled_pageviews",
    )
    changes = {
        field: {"previous": previous[field], "current": outcome[field]}
        for field in comparable
        if field in previous and field in outcome and previous[field] != outcome[field]
    }
    outcome["changes_since_last_sample"] = changes
    if changes:
        queue_event(db, org_id, "integration.changed", {
            "integration_id": row.id, "site_id": site.id,
            "provider": row.provider, "changed_fields": list(changes),
        })
    row.last_summary = outcome
    row.last_synced_at = now()
    db.commit()
    return outcome

@app.post("/v1/organizations/{org_id}/webhooks", status_code=201)
def create_webhook(org_id: str, body: WebhookCreate,
                   actor: Principal = Depends(get_principal),
                   db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin", "webhooks")
    url = normalize_url(body.endpoint)
    if urlsplit(url).scheme != "https":
        raise HTTPException(422, "Webhooks require HTTPS")
    try:
        validate_target(url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    raw_secret = secrets.token_urlsafe(36)
    row = Webhook(organization_id=org_id, endpoint=url,
                  encrypted_secret=encrypt_dict({"secret": raw_secret}),
                  events=sorted(set(body.events)), enabled=True)
    db.add(row)
    db.commit()
    return {"id": row.id, "endpoint": row.endpoint, "events": row.events,
            "signing_secret": raw_secret, "warning": "Store this secret securely; shown only once."}

@app.get("/v1/organizations/{org_id}/webhooks")
def list_webhooks(org_id: str, actor: Principal = Depends(get_principal),
                  db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    return [{"id": hook.id, "endpoint": hook.endpoint,
             "events": hook.events, "enabled": hook.enabled}
            for hook in db.scalars(select(Webhook).where(Webhook.organization_id == org_id))]

@app.delete("/v1/organizations/{org_id}/webhooks/{hook_id}", status_code=204)
def remove_webhook(org_id: str, hook_id: str, actor: Principal = Depends(get_principal),
                   db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    hook = db.scalar(select(Webhook).where(
        Webhook.id == hook_id, Webhook.organization_id == org_id
    ))
    if not hook:
        raise HTTPException(404, "Webhook not found")
    hook.enabled = False
    db.commit()
    return Response(status_code=204)

@app.post("/v1/organizations/{org_id}/feedback", status_code=201)
def create_feedback(org_id: str, body: FeedbackCreate,
                    actor: Principal = Depends(get_principal),
                    db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "editor", "crawl")
    job = job_or_404(db, org_id, body.job_id)
    if not job.summary:
        raise HTTPException(409, "Job does not have audit findings")
    valid = any(
        i.get("code") == body.issue_code and i.get("url") == body.url
        for i in job.summary.get("issues", []) if isinstance(i, dict)
    )
    if not valid:
        raise HTTPException(422, "Feedback must refer to an issue within this audit")
    entry = Feedback(organization_id=org_id, job_id=job.id,
                     issue_code=body.issue_code, url=body.url,
                     verdict=body.verdict, note=body.note, by_subject=actor.sub)
    db.add(entry)
    db.commit()
    return {"id": entry.id, "state": "received", "used_for_training": False}

@app.get("/v1/organizations/{org_id}/feedback")
def list_feedback(org_id: str, actor: Principal = Depends(get_principal),
                  db: Session = Depends(get_db)):
    org_access(db, actor, org_id, "admin")
    rows = db.scalars(select(Feedback).where(
        Feedback.organization_id == org_id
    ).order_by(Feedback.created_at.desc()).limit(100)).all()
    return [{"id": x.id, "job_id": x.job_id, "issue_code": x.issue_code,
             "url": x.url, "verdict": x.verdict, "note": x.note,
             "created_at": x.created_at} for x in rows]


@app.get("/v1/organizations/{org_id}/feedback/summary")
def feedback_summary(org_id: str, actor: Principal = Depends(get_principal),
                     db: Session = Depends(get_db)):
    """Self-selected editorial labels, not independently measured detector precision."""
    org_access(db, actor, org_id, "admin")
    from collections import defaultdict
    rows = db.scalars(select(Feedback).where(
        Feedback.organization_id == org_id
    )).all()
    counters = defaultdict(lambda: {"true_positive": 0, "false_positive": 0, "unclear": 0})
    for entry in rows:
        counters[entry.issue_code][entry.verdict] += 1
    output = []
    for code, counts in counters.items():
        evaluated = counts["true_positive"] + counts["false_positive"]
        output.append({
            "code": code, "labels": sum(counts.values()), "counts": counts,
            "reviewed_precision_proxy": (
                round(counts["true_positive"] / evaluated, 3) if evaluated >= 5 else None
            ),
            "needs_review": counts["false_positive"] >= 3,
        })
    output.sort(key=lambda r: (-r["counts"]["false_positive"], -r["labels"], r["code"]))
    return {
        "total_feedback": len(rows), "detectors": output,
        "caveat": "Reviewer labels are self-selected; they do not measure overall detector precision. No automatic training.",
    }



@app.post("/v1/organizations/{org_id}/sites/{site_id}/search-performance/sync")
async def sync_search_performance(
    org_id: str, site_id: str,
    days: int = Query(default=14, ge=1, le=31),
    actor: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Manually import up to 1,000 finalized GSC page/query/date rows."""
    org_access(db, actor, org_id, "admin", "integrations")
    site = site_or_404(db, org_id, site_id)
    if not verified(site):
        raise HTTPException(409, "Site DNS verification has expired")
    integration = db.scalar(
        select(Integration).where(
            Integration.organization_id == org_id,
            Integration.site_id == site_id,
            Integration.provider == "gsc",
        ).order_by(Integration.created_at.desc()).limit(1)
    )
    if not integration:
        raise HTTPException(409, "Connect an authorized GSC property before synchronizing")
    end = datetime.now(timezone.utc).date() - timedelta(days=3)
    start = end - timedelta(days=days - 1)
    try:
        credentials = decrypt_dict(integration.encrypted_credentials)
        rows, limit_reached = await fetch_search_rows(
            site.url, integration.config["property_url"],
            credentials["access_token"], start, end,
        )
    except (ValueError, KeyError):
        raise HTTPException(502, "GSC sync failed; check authorized OAuth access and API quotas") from None
    existing = db.scalars(select(SearchMetric).where(
        SearchMetric.organization_id == org_id,
        SearchMetric.site_id == site_id,
        SearchMetric.date >= start,
        SearchMetric.date <= end,
        SearchMetric.search_type == "web",
    )).all()
    previous = {
        (row.date, row.url, row.query): row for row in existing
    }
    for record in rows:
        key = (record["date"], record["url"], record["query"])
        current = previous.get(key)
        if current is None:
            current = SearchMetric(
                organization_id=org_id, site_id=site_id,
                date=record["date"], url=record["url"],
                query=record["query"], search_type="web",
                clicks=record["clicks"], impressions=record["impressions"],
                position=record["position"], updated_at=now(),
            )
            db.add(current)
            previous[key] = current
        else:
            current.clicks = record["clicks"]
            current.impressions = record["impressions"]
            current.position = record["position"]
            current.updated_at = now()
    # Keep only six months of historical imported query rows in this beta.
    db.execute(delete(SearchMetric).where(
        SearchMetric.organization_id == org_id,
        SearchMetric.site_id == site_id,
        SearchMetric.date < (end - timedelta(days=180)),
    ))
    db.commit()
    return {
        "site_id": site_id, "synced_rows": len(rows),
        "period_start": start, "period_end": end,
        "hit_row_limit": limit_reached,
        "coverage": "Partial top GSC Search Analytics rows; not complete site-wide search traffic.",
        "rank_note": "Average position is not an independently tracked live SERP rank.",
    }


@app.get("/v1/organizations/{org_id}/sites/{site_id}/search-performance")
def read_search_performance(
    org_id: str, site_id: str,
    days: int = Query(default=90, ge=1, le=180),
    keyword: str = Query(default="", max_length=120),
    actor: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    org_access(db, actor, org_id, "viewer", "read")
    site_or_404(db, org_id, site_id)
    first_date = datetime.now(timezone.utc).date() - timedelta(days=days)
    items = db.scalars(select(SearchMetric).where(
        SearchMetric.organization_id == org_id,
        SearchMetric.site_id == site_id,
        SearchMetric.date >= first_date,
        SearchMetric.search_type == "web",
    ).order_by(SearchMetric.date.desc()).limit(10000)).all()
    rows = [{
        "date": metric.date, "url": metric.url, "query": metric.query,
        "clicks": metric.clicks, "impressions": metric.impressions,
        "position": metric.position,
    } for metric in items]
    response = summarize_search_rows(rows, keyword=keyword)
    response["site_id"] = site_id
    response["rows_considered"] = len(items)
    response["rows_capped"] = len(items) == 10000
    response["keyword_filter"] = keyword
    return response
