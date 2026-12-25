"""Isolated polling worker for crawler jobs and outbound signed webhook deliveries.

Run in a network-restricted container with no public-facing ports.
"""
from __future__ import annotations

import asyncio
from datetime import timedelta, timezone
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import CrawlJob, Site, now
from .storage import put_bytes
from .webhooks import dispatch_pending, queue_event

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("seo_fixer.worker")
OUTPUT_FILES = {
    "summary.json", "pages.csv", "issues.csv", "report.md",
    "content.csv", "competitor_gaps.csv", "performance.json",
    "performance.csv", "mobile.json", "mobile.csv", "graph.json",
    "fix_proposals.json", "anomalies.json",
}

def claim_job(db: Session) -> CrawlJob | None:
    """Lock and claim one job; SKIP LOCKED supported by PostgreSQL."""
    current = now()
    # Terminally fail abandoned jobs that have exhausted their retry budget.
    stranded = db.scalars(
        select(CrawlJob).where(
            CrawlJob.status == "running",
            CrawlJob.attempts >= 3,
            CrawlJob.lease_until < current,
        ).limit(20).with_for_update(skip_locked=True)
    ).all()
    for expired in stranded:
        expired.status = "failed"
        expired.lease_until = None
        expired.finished_at = current
        expired.error = "Worker lease expired after final attempt"
        queue_event(db, expired.organization_id, "crawl.failed", {
            "job_id": expired.id, "site_id": expired.site_id,
            "message": "Worker stopped before completing its final attempt",
        })
    if stranded:
        db.commit()
    candidates = (
        select(CrawlJob).where(
            or_(
                (CrawlJob.status == "queued") & (CrawlJob.next_attempt_at <= current),
                (CrawlJob.status == "running") & (CrawlJob.lease_until < current),
            ),
            CrawlJob.attempts < 3,
        )
        .order_by(CrawlJob.created_at, CrawlJob.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    job = db.scalar(candidates)
    if not job:
        return None
    job.attempts += 1
    job.status = "running"
    job.started_at = current
    job.lease_until = current + timedelta(hours=1)
    db.commit()
    db.refresh(job)
    return job

def _clean_summary(content: dict) -> dict:
    """Avoid persisting raw body texts in the SaaS service's relational DB."""
    for page in content.get("pages", []):
        page.pop("body_text", None)
        page.pop("paragraphs", None)
    return content

def execute_crawl(job: CrawlJob, site: Site) -> tuple[dict, str, bool]:
    """Execute bounded crawl via fixed argument vector, never shell interpolation."""
    from .api import verified
    if not verified(site):
        raise ValueError("Site DNS ownership verification has expired")
    with tempfile.TemporaryDirectory(prefix="seo-fixer-") as temp:
        output = Path(temp) / "results"
        args = [
            sys.executable, "-m", "seo_fixer.cli", "crawl", site.url,
            "--max-pages", str(min(500, site.max_pages)),
            "--max-depth", str(min(8, site.max_depth)),
            "--concurrency", "2", "--delay", "1.2",
            "--timeout", "15", "--output", str(output),
            "--sitemap-mode", site.sitemap_mode or "none",
        ]
        if site.keywords:
            import csv
            keys = Path(temp) / "keywords.csv"
            with keys.open("w", newline="", encoding="utf-8") as fp:
                writer = csv.DictWriter(fp, fieldnames=["url", "keyword"])
                writer.writeheader()
                for keyword in site.keywords[:20]:
                    writer.writerow({"url": site.url, "keyword": keyword})
            args.extend(["--keyword-map", str(keys)])
        # The worker does not use --allow-private or auto-apply fixes.
        proc = subprocess.run(
            args, capture_output=True, text=True, timeout=45 * 60,
            check=False, env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        if proc.returncode:
            raise RuntimeError("Crawler exited unsuccessfully; inspect restricted worker logs")
        summary_path = output / "summary.json"
        if not summary_path.exists():
            raise RuntimeError("Crawler did not generate a summary")
        summary = _clean_summary(json.loads(summary_path.read_text(encoding="utf-8")))
        summary["source"] = "crawler"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
        prefix = f"{job.organization_id}/{job.id}"
        for name in OUTPUT_FILES:
            path = output / name
            if path.is_file():
                put_bytes(f"{prefix}/{name}", path.read_bytes())
        anomaly_path = output / "anomalies.json"
        has_anomalies = False
        if anomaly_path.exists():
            anomaly = json.loads(anomaly_path.read_text(encoding="utf-8"))
            has_anomalies = bool(anomaly.get("outliers") or anomaly.get("regressions"))
        return summary, prefix, has_anomalies

def finish_job(db: Session, job_id: str, attempt: int,
               result: tuple[dict, str, bool] | None, error: str | None = None) -> None:
    job = db.get(CrawlJob, job_id)
    if not job or job.status != "running" or job.attempts != attempt:
        return  # An expired lease was picked up by another worker.
    job.lease_until = None
    if result is not None:
        summary, prefix, has_anomalies = result
        job.status = "completed"
        job.finished_at = now()
        job.summary = summary
        job.artifact_prefix = prefix
        queue_event(db, job.organization_id, "crawl.completed", {
            "job_id": job.id, "site_id": job.site_id,
            "total_pages": summary.get("total_pages", 0),
            "total_issues": summary.get("total_issues", 0),
        })
        if has_anomalies:
            queue_event(db, job.organization_id, "crawl.anomaly", {
                "job_id": job.id, "site_id": job.site_id
            })
    elif job.attempts >= 3:
        job.status = "failed"
        job.finished_at = now()
        job.error = (error or "Crawler unavailable")[:255]
        queue_event(db, job.organization_id, "crawl.failed", {
            "job_id": job.id, "site_id": job.site_id,
            "message": "Crawl failed after bounded retries",
        })
    else:
        job.status = "queued"
        job.error = (error or "Temporary crawler error")[:255]
        job.next_attempt_at = now() + timedelta(minutes=2 ** job.attempts)
    db.commit()

def run_once() -> bool:
    with SessionLocal() as db:
        job = claim_job(db)
        if not job:
            return False
        site = db.get(Site, job.site_id)
        if not site or site.organization_id != job.organization_id:
            finish_job(db, job.id, job.attempts, None, "Site unavailable or tenant mismatch")
            return True
        try:
            result = execute_crawl(job, site)
            finish_job(db, job.id, job.attempts, result)
            log.info("Crawl %s finished", job.id)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError):
            finish_job(db, job.id, job.attempts, None, "Crawler execution failed")
            log.warning("Crawl %s failed; retry according to policy", job.id)
        return True

def main() -> None:
    while True:
        did_work = run_once()
        try:
            with SessionLocal() as db:
                asyncio.run(dispatch_pending(db))
        except Exception:
            log.exception("Webhook dispatcher error (details hidden from tenant)")
        if not did_work:
            time.sleep(4)

if __name__ == "__main__":
    main()
