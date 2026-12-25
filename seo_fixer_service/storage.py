"""Artifact storage: local volume for compose; S3 for EKS (prefix scoped to tenant)."""
from __future__ import annotations
import os
from pathlib import Path
import re

SAFE_KEY = re.compile(r"^[A-Za-z0-9_-]{1,80}(?:/[A-Za-z0-9_.-]{1,100}){1,5}$")

def safe_key(value: str) -> str:
    if not SAFE_KEY.fullmatch(value) or ".." in value:
        raise ValueError("Invalid artifact storage key")
    return value

def put_bytes(key: str, value: bytes) -> None:
    safe_key(key)
    if len(value) > 15_000_000:
        raise ValueError("Artifact exceeds 15MB")
    if os.getenv("OBJECT_STORE", "local") == "gcs":
        from google.cloud import storage
        bucket = storage.Client().bucket(os.environ["GCS_BUCKET"])
        blob = bucket.blob(key)
        blob.upload_from_string(value)
        return
    if os.getenv("OBJECT_STORE", "local") == "s3":
        import boto3
        bucket = os.environ["S3_BUCKET"]
        opts = {"endpoint_url": os.getenv("S3_ENDPOINT_URL")} if os.getenv("S3_ENDPOINT_URL") else {}
        boto3.client("s3", **opts).put_object(
            Bucket=bucket, Key=key, Body=value,
            ServerSideEncryption="AES256", ContentType="application/json"
            if key.endswith(".json") else "text/plain",
        )
        return
    root = Path(os.getenv("ARTIFACT_DIR", "/data/artifacts")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    path = root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value)

def get_bytes(key: str) -> bytes:
    safe_key(key)
    if os.getenv("OBJECT_STORE", "local") == "gcs":
        from google.cloud import storage
        bucket = storage.Client().bucket(os.environ["GCS_BUCKET"])
        return bucket.blob(key).download_as_bytes()
    if os.getenv("OBJECT_STORE", "local") == "s3":
        import boto3
        opts = {"endpoint_url": os.getenv("S3_ENDPOINT_URL")} if os.getenv("S3_ENDPOINT_URL") else {}
        body = boto3.client("s3", **opts).get_object(
            Bucket=os.environ["S3_BUCKET"], Key=key
        )["Body"]
        return body.read(15_000_001)
    path = Path(os.getenv("ARTIFACT_DIR", "/data/artifacts")).resolve() / key
    return path.read_bytes()
