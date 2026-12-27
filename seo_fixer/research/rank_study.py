"""Offline ranking-association research; correlations do not establish SEO causality."""
from __future__ import annotations

import csv
import json
from pathlib import Path

FEATURES = ("referring_domains", "word_count", "lcp_ms", "cls", "link_flow", "content_score")


def ranking_research(source: str | Path, output: str | Path) -> dict:
    try:
        import numpy as np
        import lightgbm as lgb
        from scipy.stats import spearmanr
        from sklearn.model_selection import GroupShuffleSplit
        from sklearn.metrics import mean_absolute_error
    except ImportError as exc:
        raise ValueError("Install ML dependencies: pip install 'seo-fixer[ml]'") from exc
    rows = []
    with Path(source).open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        if not {"keyword", "rank", *FEATURES} <= set(reader.fieldnames or []):
            raise ValueError("Ranking CSV requires keyword,rank and all ranking feature columns")
        for n, row in enumerate(reader, 1):
            if n > 20_000:
                raise ValueError("Ranking data exceeds 20,000 rows")
            try:
                values = [float(row[f]) for f in FEATURES]
                rank = int(row["rank"])
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Invalid ranking row {n}") from exc
            if not 1 <= rank <= 100 or not row["keyword"]:
                raise ValueError(f"Invalid keyword/rank at row {n}")
            if any(not np.isfinite(x) for x in values):
                raise ValueError(f"Nonfinite feature at row {n}")
            rows.append({"keyword": row["keyword"], "rank": rank, "features": values})
    if len(rows) < 60 or len({r["keyword"] for r in rows}) < 6:
        raise ValueError("Ranking study requires 60 results across six keywords")

    x = np.array([r["features"] for r in rows])
    y = np.array([r["rank"] for r in rows])
    grouping = [r["keyword"] for r in rows]
    correlations = {}
    for i, field in enumerate(FEATURES):
        corr, p_value = spearmanr(x[:, i], y)
        correlations[field] = {
            "spearman_rho": round(float(corr), 4) if np.isfinite(corr) else None,
            "p_value": round(float(p_value), 5) if np.isfinite(p_value) else None,
        }
    train, test = next(GroupShuffleSplit(
        n_splits=1, test_size=.3, random_state=42
    ).split(x, y, groups=grouping))
    if len(test) < 10:
        raise ValueError("Insufficient held-out keyword examples")
    model = lgb.LGBMRegressor(
        n_estimators=80, learning_rate=.05, max_depth=4,
        num_leaves=10, min_child_samples=4, verbosity=-1, random_state=42
    )
    model.fit(x[train], y[train])
    prediction = model.predict(x[test])
    baseline = np.full(len(test), np.median(y[train]))
    payload = {
        "rows": len(rows), "keywords": len(set(grouping)),
        "heldout_keywords": sorted({grouping[i] for i in test}),
        "holdout_mae_positions": round(float(mean_absolute_error(y[test], prediction)), 3),
        "baseline_mae_positions": round(float(mean_absolute_error(y[test], baseline)), 3),
        "correlations": correlations,
        "scope": (
            "Observational convenience sample with confounding, SERP sampling "
            "and keyword selection bias. NO causal ranking factor conclusions or estimated uplift."
        ),
    }
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload
