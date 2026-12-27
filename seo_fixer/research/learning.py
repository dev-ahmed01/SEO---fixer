"""Optional LightGBM *future* traffic model trained on labeled historical snapshots.

No model is supplied by default. All features must predate the supervised target
window. A site-grouped holdout is required before publishing an evaluation.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from statistics import median

FEATURES = [
    "url_depth", "incoming_links", "link_flow", "word_count",
    "content_score", "lab_score", "mobile_parity",
    "gsc_impressions_previous", "ga_sessions_previous",
]
TARGET = "future_organic_sessions"


def read_training_csv(path: str | Path) -> list[dict]:
    rows = []
    with Path(path).open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        if not {"site", "url", TARGET, *FEATURES} <= set(reader.fieldnames or []):
            raise ValueError("Training CSV needs site,url,future_organic_sessions and all feature columns")
        for index, row in enumerate(reader, 1):
            if index > 100_000:
                raise ValueError("Training file exceeds 100,000 rows")
            try:
                record = {name: float(row[name]) if row[name] not in ("", None) else None
                          for name in FEATURES}
                target = float(row[TARGET])
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Invalid numeric data at row {index}") from exc
            if target < 0 or target != target:
                raise ValueError("Traffic labels must be nonnegative finite numbers")
            if not row["site"] or not row["url"]:
                raise ValueError("site and url are required")
            record.update({"site": row["site"], "url": row["url"], TARGET: target})
            rows.append(record)
    if len(rows) < 60 or len({r["site"] for r in rows}) < 6:
        raise ValueError("At least 60 examples across six independent sites required")
    return rows


def train_importance(
    csv_file: str | Path, output: str | Path, seed: int = 42,
) -> dict:
    try:
        import lightgbm as lgb
        import numpy as np
        from sklearn.metrics import mean_absolute_error
        from sklearn.model_selection import GroupShuffleSplit
    except ImportError as exc:
        raise ValueError("Install ML dependencies: pip install 'seo-fixer[ml]'") from exc
    samples = read_training_csv(csv_file)
    from math import isfinite, log1p
    if any(any(v is not None and not isfinite(v) for f,v in row.items() if f in FEATURES)
           for row in samples):
        raise ValueError("Feature values must be finite when supplied")
    groups = [row["site"] for row in samples]
    train_index, test_index = next(GroupShuffleSplit(
        test_size=.25, n_splits=1, random_state=seed
    ).split(samples, groups=groups))
    def build(indices):
        x = [[float("nan") if row[f] is None else row[f] for f in FEATURES]
             for row in (samples[i] for i in indices)]
        y = [log1p(samples[i][TARGET]) for i in indices]
        return np.array(x, dtype=float), np.array(y, dtype=float)
    x_train, y_train = build(train_index)
    x_test, y_test = build(test_index)
    if len(test_index) < 10:
        raise ValueError("Not enough held-out site examples for evaluation")
    model = lgb.LGBMRegressor(
        n_estimators=70, learning_rate=.05, max_depth=4, num_leaves=12,
        min_child_samples=5, verbosity=-1, random_state=seed
    )
    model.fit(x_train, y_train)
    actual = np.expm1(y_test)
    prediction = np.maximum(0, np.expm1(model.predict(x_test)))
    baseline = [median(np.expm1(y_train))] * len(actual)
    metrics = {
        "train_examples": len(train_index), "test_examples": len(test_index),
        "train_sites": sorted(set(groups[i] for i in train_index)),
        "test_sites": sorted(set(groups[i] for i in test_index)),
        "holdout_mae": round(float(mean_absolute_error(actual, prediction)), 3),
        "baseline_mae": round(float(mean_absolute_error(actual, baseline)), 3),
        "features": FEATURES, "target": TARGET, "seed": seed,
        "scope": "Experimental future traffic prediction on unseen sites, not Google ranking score.",
        "warning": "Use only features recorded BEFORE the future target period; assess selection bias and leakage.",
    }
    dest = Path(output)
    if dest.exists():
        raise ValueError("Model destination exists; choose a new path")
    dest.mkdir(parents=True, exist_ok=False)
    model.booster_.save_model(str(dest / "model.txt"))
    (dest / "metadata.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def predict_importance(model_dir: str | Path, records: list[dict]) -> list[float]:
    try:
        import lightgbm as lgb
        import numpy as np
    except ImportError as exc:
        raise ValueError("Install ML dependencies: pip install 'seo-fixer[ml]'") from exc
    source = Path(model_dir)
    meta = json.loads((source / "metadata.json").read_text(encoding="utf-8"))
    if meta.get("features") != FEATURES or meta.get("target") != TARGET:
        raise ValueError("Incompatible importance model metadata")
    model = lgb.Booster(model_file=str(source / "model.txt"))
    matrix = np.array([
        [float("nan") if row.get(f) is None else float(row[f]) for f in FEATURES]
        for row in records
    ], dtype=float)
    if not len(records):
        return []
    return [round(max(0, float(np.expm1(item))), 2) for item in model.predict(matrix)]


def priority_from_report(report_path: str | Path, model_dir: str | Path,
                         output: str | Path) -> list[dict]:
    """Build a previous-crawl priority file. No new/uncrawled URLs are predicted."""
    from urllib.parse import urlsplit
    payload = json.loads(Path(report_path).read_text(encoding="utf-8"))
    graph_path = Path(report_path).with_name("graph.json")
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    index = {n["id"]: n for n in graph["nodes"]}
    records = []
    for p in payload.get("pages", []):
        if p["url"] not in index:
            continue
        n = index[p["url"]]
        c = p.get("content") or {}
        records.append({
            "url": p["url"],
            "url_depth": len([x for x in urlsplit(p["url"]).path.split("/") if x]),
            "incoming_links": n["incoming"],
            "link_flow": n["link_flow"],
            "word_count": c.get("word_count"),
            "content_score": c.get("quality_score"),
            "lab_score": None, "mobile_parity": None,
            "gsc_impressions_previous": None, "ga_sessions_previous": None,
        })
    values = predict_importance(model_dir, records)
    result = [{"url": r["url"], "priority": val} for r, val in zip(records, values)]
    dest = Path(output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=["url", "priority"])
        writer.writeheader()
        writer.writerows(result)
    return result


def read_priority_csv(path: str | Path) -> dict[str, float]:
    from math import isfinite
    from seo_fixer.foundation.core import normalize_url
    scores = {}
    with Path(path).open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        if not {"url", "priority"} <= set(reader.fieldnames or []):
            raise ValueError("Priority CSV requires url,priority")
        for index, row in enumerate(reader, 1):
            if index > 100_000:
                raise ValueError("Priority CSV exceeds 100,000 rows")
            try:
                score = float(row["priority"])
                url = normalize_url(row["url"])
            except (ValueError, TypeError) as exc:
                raise ValueError(f"Invalid priority row {index}") from exc
            if not isfinite(score):
                raise ValueError("Priority scores must be finite")
            scores[url] = score
    return scores
