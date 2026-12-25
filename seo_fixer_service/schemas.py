"""Strict, bounded API request/response contracts."""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, Field

class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)

class MemberPut(BaseModel):
    subject: str = Field(min_length=3, max_length=255)
    role: Literal["viewer", "editor", "admin"]

class KeyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    scopes: list[Literal["read", "crawl", "integrations", "webhooks"]] = Field(
        default_factory=lambda: ["read"], min_length=1, max_length=4)
    expires_in_days: int = Field(default=90, ge=1, le=365)

class SiteCreate(BaseModel):
    name: str = Field(min_length=2, max_length=130)
    url: str = Field(min_length=10, max_length=2048)
    max_pages: int = Field(default=100, ge=1, le=500)
    max_depth: int = Field(default=3, ge=0, le=8)
    frequency: Literal["manual", "daily", "weekly"] = "manual"
    sitemap_mode: Literal["none", "generic", "wordpress"] = "none"

class SiteUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=130)
    max_pages: int | None = Field(default=None, ge=1, le=500)
    max_depth: int | None = Field(default=None, ge=0, le=8)
    frequency: Literal["manual", "daily", "weekly"] | None = None
    sitemap_mode: Literal["none", "generic", "wordpress"] | None = None
    keywords: list[str] | None = Field(default=None, max_length=20)
    competitors: list[str] | None = Field(default=None, max_length=10)

class IntegrationCreate(BaseModel):
    provider: Literal["wordpress", "shopify", "ga4", "gsc"]
    site_id: str
    config: dict = Field(default_factory=dict)
    credentials: dict = Field(default_factory=dict)

class WebhookCreate(BaseModel):
    endpoint: str = Field(min_length=12, max_length=2048)
    events: list[Literal["crawl.completed", "crawl.failed", "crawl.anomaly", "integration.changed"]] = Field(
        min_length=1, max_length=4)

class FeedbackCreate(BaseModel):
    job_id: str
    issue_code: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=10, max_length=2048)
    verdict: Literal["true_positive", "false_positive", "unclear"]
    note: str = Field(default="", max_length=2000)

class AuditImport(BaseModel):
    site_id: str
    summary: dict
