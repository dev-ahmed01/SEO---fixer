"""Event delivery with signed HMAC payloads, retries, and bounded failure state."""
from __future__ import annotations
from datetime import timedelta
import hashlib
import hmac
import json
import secrets

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from seo_fixer.core import validate_target

from .models import Delivery, Webhook, now
from .secrets import decrypt_dict

EVENTS = {"crawl.completed", "crawl.failed", "crawl.anomaly", "integration.changed"}

def queue_event(db: Session, organization_id: str, name: str, payload: dict) -> int:
    if name not in EVENTS:
        raise ValueError("Unsupported event")
    hooks = db.scalars(select(Webhook).where(
        Webhook.organization_id == organization_id, Webhook.enabled.is_(True)
    )).all()
    count = 0
    for hook in hooks:
        if name in (hook.events or []):
            db.add(Delivery(organization_id=organization_id, webhook_id=hook.id,
                            event=name, payload=payload))
            count += 1
    return count

async def dispatch_pending(db: Session, limit: int = 20,
                           client: httpx.AsyncClient | None = None) -> int:
    """Only dedicated delivery workers should call this, with strict egress firewalling."""
    entries = db.scalars(select(Delivery).where(
        Delivery.status == "pending", Delivery.next_attempt_at <= now()
    ).order_by(Delivery.created_at).limit(limit).with_for_update(skip_locked=True)).all()
    owns = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=8, trust_env=False, follow_redirects=False)
    completed = 0
    try:
        for item in entries:
            hook = db.get(Webhook, item.webhook_id)
            if not hook or not hook.enabled or hook.organization_id != item.organization_id:
                item.status = "cancelled"
                continue
            try:
                validate_target(hook.endpoint)
                secret = decrypt_dict(hook.encrypted_secret)["secret"]
                body = json.dumps({
                    "id": item.id, "event": item.event, "organization_id": item.organization_id,
                    "created_at": item.created_at.isoformat(), "data": item.payload,
                }, separators=(",", ":"), sort_keys=True).encode()
                digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
                response = await client.post(hook.endpoint, content=body, headers={
                    "Content-Type": "application/json",
                    "X-SEO-Fixer-Signature": "sha256=" + digest,
                    "X-SEO-Fixer-Delivery": item.id,
                })
                response.raise_for_status()
                item.status = "delivered"
                completed += 1
            except (ValueError, httpx.HTTPError, KeyError):
                item.attempts += 1
                if item.attempts >= 5:
                    item.status = "failed"
                else:
                    item.next_attempt_at = now() + timedelta(minutes=min(60, 2 ** item.attempts))
        db.commit()
    finally:
        if owns:
            await client.aclose()
    return completed
