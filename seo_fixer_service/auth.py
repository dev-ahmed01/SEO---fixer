"""OIDC JWT + hashed API key authentication, with scoped role enforcement."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import os
import secrets

from fastapi import Depends, HTTPException, Request
import jwt
from jwt import PyJWKClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import APIKey, Membership, now

ROLES = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}
SCOPES = {"read", "crawl", "integrations", "webhooks"}
_jwks = None

@dataclass(frozen=True)
class Principal:
    sub: str
    kind: str
    organization_id: str | None = None
    scopes: frozenset[str] = frozenset()

def api_key_digest(value: str) -> str:
    pepper = os.getenv("API_KEY_PEPPER", "")
    if len(pepper) < 32:
        raise RuntimeError("API_KEY_PEPPER must be set to at least 32 characters")
    return hmac.new(pepper.encode(), value.encode(), hashlib.sha256).hexdigest()

def mint_api_key() -> str:
    return "sfk_" + secrets.token_urlsafe(36)

def _verify_jwt(token: str) -> dict:
    global _jwks
    issuer = os.getenv("OIDC_ISSUER", "").rstrip("/")
    audience = os.getenv("OIDC_AUDIENCE", "")
    jwks_url = os.getenv("OIDC_JWKS_URL", "")
    if not all((issuer, audience, jwks_url)) or not jwks_url.startswith("https://"):
        raise HTTPException(503, "OIDC identity provider not configured")
    try:
        if _jwks is None:
            _jwks = PyJWKClient(jwks_url, cache_keys=True, lifespan=300)
        signing_key = _jwks.get_signing_key_from_jwt(token)
        return jwt.decode(token, signing_key.key, algorithms=["RS256"],
                          audience=audience, issuer=issuer,
                          options={"require": ["exp", "iss", "sub", "aud"]})
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, "Invalid bearer token") from None

def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    authorization = request.headers.get("authorization", "")
    if authorization.startswith("Bearer "):
        claims = _verify_jwt(authorization[7:])
        return Principal(sub=str(claims["sub"]), kind="user")
    if authorization.startswith("ApiKey "):
        token = authorization[7:]
        if len(token) < 25 or not token.startswith("sfk_"):
            raise HTTPException(401, "Invalid API key")
        digest = api_key_digest(token)
        record = db.scalar(select(APIKey).where(APIKey.digest == digest))
        if not record or record.revoked_at or (
            record.expires_at and record.expires_at.replace(tzinfo=timezone.utc) <= now()
        ):
            raise HTTPException(401, "Invalid or expired API key")
        return Principal(sub=f"key:{record.id}", kind="key",
                         organization_id=record.organization_id,
                         scopes=frozenset(record.scopes or []))
    raise HTTPException(401, "Bearer access token or ApiKey required")

def require_org(db: Session, principal: Principal, org_id: str, role: str = "viewer",
                scope: str = "read") -> None:
    if principal.kind == "key":
        if principal.organization_id != org_id or scope not in principal.scopes:
            raise HTTPException(403, "API key scope or organization denied")
        if role in {"owner", "admin"}:
            raise HTTPException(403, "User identity required for administration")
        return
    membership = db.get(Membership, (org_id, principal.sub))
    if not membership or ROLES.get(membership.role, 0) < ROLES[role]:
        raise HTTPException(403, "Organization permission denied")

def user_only(principal: Principal):
    if principal.kind != "user":
        raise HTTPException(403, "Interactive user identity required")
