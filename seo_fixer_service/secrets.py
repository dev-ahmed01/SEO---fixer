"""Envelope placeholder using Fernet. Production requires managed keys / rotation."""
from __future__ import annotations
import json
import os

from cryptography.fernet import Fernet, InvalidToken

def _cipher() -> Fernet:
    key = os.getenv("CREDENTIAL_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError("CREDENTIAL_ENCRYPTION_KEY is required")
    return Fernet(key.encode("ascii"))

def encrypt_dict(value: dict) -> str:
    return _cipher().encrypt(json.dumps(value).encode()).decode("ascii")

def decrypt_dict(value: str) -> dict:
    try:
        return json.loads(_cipher().decrypt(value.encode("ascii")))
    except (InvalidToken, ValueError):
        raise ValueError("Stored integration credentials cannot be decrypted") from None
