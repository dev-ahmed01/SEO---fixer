"""Database-backed daily/weekly crawler scheduler, safe across PostgreSQL replicas."""
from __future__ import annotations
from datetime import timedelta
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session
from .db import SessionLocal
from .models import CrawlJob, Site, now

log = logging.getLogger("seo_fixer.scheduler")

def enqueue_due(db: Session, limit: int = 50) -> int:
    from .api import verified
    current = now()
    due = db.scalars(
        select(Site).where(
            Site.frequency.in_(("daily", "weekly")),
            Site.next_due_at <= current,
        ).order_by(Site.next_due_at).limit(limit).with_for_update(skip_locked=True)
    ).all()
    count = 0
    for site in due:
        if not verified(site):
            site.next_due_at = current + timedelta(days=1)
            continue
        running = db.scalar(select(CrawlJob.id).where(
            CrawlJob.organization_id == site.organization_id,
            CrawlJob.site_id == site.id,
            CrawlJob.status.in_(("queued", "running")),
        ).limit(1))
        if not running:
            db.add(CrawlJob(organization_id=site.organization_id, site_id=site.id,
                            status="queued", trigger="schedule", origin="crawler"))
            count += 1
        # Advance next run consistently even if an existing job is active.
        site.next_due_at = current + timedelta(days=1 if site.frequency == "daily" else 7)
    db.commit()
    return count

def main() -> None:
    logging.basicConfig(level="INFO")
    while True:
        try:
            with SessionLocal() as db:
                result = enqueue_due(db)
                if result:
                    log.info("Queued %s scheduled crawls", result)
        except Exception:
            log.exception("Scheduler tick failed")
        time.sleep(60)

if __name__ == "__main__":
    main()
