import csv
import json
import pytest

from seo_fixer.core import Audit, Page
from seo_fixer.learning import FEATURES, predict_importance, train_importance
from seo_fixer.anomalies import isolate_page_outliers
from seo_fixer.rank_study import ranking_research


def test_lightgbm_importance_train_validate_and_predict(tmp_path):
    pytest.importorskip("lightgbm")
    file = tmp_path / "training.csv"
    with file.open("w", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=["site", "url", *FEATURES, "future_organic_sessions"])
        writer.writeheader()
        for site in range(8):
            for n in range(12):
                row = {"site": f"domain-{site}.example", "url": f"https://domain-{site}.example/p/{n}",
                       "future_organic_sessions": n * 3 + site}
                for feature in FEATURES:
                    row[feature] = n + site * .1
                writer.writerow(row)
    output = tmp_path / "model"
    metrics = train_importance(file, output)
    assert set(metrics["train_sites"]).isdisjoint(metrics["test_sites"])
    assert metrics["test_examples"] >= 10
    assert (output / "model.txt").exists()
    scores = predict_importance(output, [{f: 2 for f in FEATURES}])
    assert len(scores) == 1
    assert scores[0] >= 0


def test_isolation_forest_anomaly_flagging():
    pytest.importorskip("sklearn")
    audit = Audit("https://example.com/")
    for i in range(30):
        p = Page(f"https://example.com/p/{i}", status=200)
        p.content = {
            "word_count": 1000 if i == 29 else 200 + (i % 4),
            "quality_score": 10 if i == 29 else 80,
            "text_html_ratio": .01 if i == 29 else .2,
            "heading_level_jumps": 9 if i == 29 else 0,
        }
        p.elapsed_ms = 10000 if i == 29 else 200
        audit.pages.append(p)
    outliers = isolate_page_outliers(audit)
    assert any(row["url"].endswith("/29") for row in outliers)


def test_ranking_associations_are_explicitly_noncausal(tmp_path):
    pytest.importorskip("lightgbm")
    file = tmp_path / "ranking.csv"
    from seo_fixer.rank_study import FEATURES as RANK_COLUMNS
    with file.open("w", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=["keyword", "rank", *RANK_COLUMNS])
        writer.writeheader()
        for group in range(8):
            for rank in range(1, 11):
                row = {"keyword": f"topic-{group}", "rank": rank}
                for i, key in enumerate(RANK_COLUMNS):
                    row[key] = rank * (i + 1) + group
                writer.writerow(row)
    metrics = ranking_research(file, tmp_path / "rank_study.json")
    assert "NO causal" in metrics["scope"]
    assert len(metrics["heldout_keywords"]) > 0
    assert (tmp_path / "rank_study.json").exists()
