"""Private authenticated optional importance inference service; no automated training."""
from __future__ import annotations
import hmac
import os
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from seo_fixer.learning import FEATURES, predict_importance

app = FastAPI(title="SEO Fixer private ML inference", docs_url=None, redoc_url=None)

class PredictRequest(BaseModel):
    records: list[dict] = Field(min_length=1, max_length=50)

@app.get("/healthz")
def health():
    return {"ok": True, "model_present": os.path.isfile(
        os.path.join(os.getenv("MODEL_DIR", "/models/traffic"), "model.txt")
    )}

@app.post("/internal/importance")
def importance(data: PredictRequest, x_internal_token: str | None = Header(default=None)):
    expected = os.getenv("INTERNAL_ML_TOKEN", "")
    if len(expected) < 32 or not x_internal_token or not hmac.compare_digest(expected, x_internal_token):
        raise HTTPException(403, "Internal service token required")
    for record in data.records:
        if set(record) - set(FEATURES):
            raise HTTPException(422, "Unexpected importance model feature")
    try:
        values = predict_importance(os.getenv("MODEL_DIR", "/models/traffic"), data.records)
    except (ValueError, FileNotFoundError, OSError):
        raise HTTPException(503, "Importance model not configured or incompatible") from None
    return {
        "estimated_future_sessions": values,
        "warning": "Experimental supervised estimates, not Google ranking predictions",
    }
