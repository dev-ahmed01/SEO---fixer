"""Optional Isolation Forest diagnostics and transparent historical change rules."""
from __future__ import annotations

from statistics import median

from seo_fixer.foundation.core import Audit, Issue


def isolate_page_outliers(audit: Audit, contamination: float = .08) -> list[dict]:
    """Flags unusual pages within this crawl, not necessarily SEO defects."""
    if not .01 <= contamination <= .2:
        raise ValueError("Outlier contamination must be between .01 and .2")
    try:
        import numpy as np
        from sklearn.ensemble import IsolationForest
        from sklearn.impute import SimpleImputer
    except ImportError as exc:
        raise ValueError("Install ML dependencies: pip install 'seo-fixer[ml]'") from exc
    pages = [p for p in audit.pages if p.content]
    if len(pages) < 20:
        return []
    raw = [[
        p.content.get("word_count"),
        p.content.get("quality_score"),
        p.content.get("text_html_ratio"),
        p.content.get("heading_level_jumps"),
        p.elapsed_ms if p.elapsed_ms else None,
    ] for p in pages]
    matrix = SimpleImputer(strategy="median").fit_transform(np.array(raw, dtype=float))
    model = IsolationForest(n_estimators=120, contamination=contamination, random_state=42)
    labels = model.fit_predict(matrix)
    strengths = model.decision_function(matrix)
    return sorted([
        {"url": p.url, "outlier_score": round(float(score), 4),
         "observation": "Unusual multivariate page metrics; manual investigation required.",
         "features": ["word_count", "content_score", "text_html_ratio",
                      "heading_jumps", "response_ms"]}
        for p, label, score in zip(pages, labels, strengths) if label == -1
    ], key=lambda row: row["outlier_score"])


def history_regressions(audit: Audit, db_path: str) -> list[dict]:
    """Only compare metrics present in both the prior and current observations."""
    from seo_fixer.reporting.history import load_page_history
    changes = []
    for page in audit.pages:
        prior = load_page_history(db_path, page.url)
        if not prior:
            continue
        prev = prior[-1]
        if prev.get("status") == 200 and page.status >= 400:
            changes.append({
                "url": page.url, "signal": "http_regression",
                "previous": 200, "current": page.status,
                "note": "Previously successful page now returns an error.",
            })
        if not page.content:
            continue
        old = prev.get("content_score")
        new = page.content.get("quality_score")
        if old is not None and new is not None and old - new >= 20:
            changes.append({
                "url": page.url, "signal": "content_score_drop",
                "previous": old, "current": new,
                "note": "Heuristic content score fell by at least 20 points between crawls.",
            })
        old_words = prev.get("word_count")
        current_words = page.content.get("word_count")
        if old_words is not None and old_words >= 100 and current_words is not None and current_words < old_words * .6:
            changes.append({
                "url": page.url, "signal": "body_text_shrink",
                "previous": old_words, "current": current_words,
                "note": "Extracted word count decreased by more than 40%.",
            })
    return changes


def anomaly_issues(outliers: list[dict], regressions: list[dict]) -> list[Issue]:
    result = []
    for row in outliers:
        result.append(Issue(
            "page_metric_outlier", "info", row["url"], row["observation"],
            "Compare this page's metrics with comparable page types before acting.",
            str(row["outlier_score"]),
        ))
    for row in regressions:
        result.append(Issue(
            "historical_regression", "medium", row["url"], row["note"],
            "Compare the current and previous crawl snapshots and investigate the change.",
            f"{row['signal']}: {row['previous']} -> {row['current']}",
        ))
    return result
