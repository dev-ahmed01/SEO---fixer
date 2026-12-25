import csv
import json

import pytest

from seo_fixer.training import read_corpus, partition_by_site


def labeled_corpus(path):
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=[
            "site", "keyword", "text", "relevance", "depth", "uniqueness"
        ])
        writer.writeheader()
        for site in range(10):
            for index in range(5):
                label = index % 2
                writer.writerow({
                    "site": f"domain-{site}.example", "keyword": "coworking",
                    "text": "Office space planning and workspace design insights. " * 4 +
                            f"Site {site} paragraph {index}.",
                    "relevance": label, "depth": 1 - label, "uniqueness": label,
                })


def test_site_based_train_holdout_and_binary_labels(tmp_path):
    path = tmp_path / "labels.csv"
    labeled_corpus(path)
    samples = read_corpus(path)
    assert len(samples) == 50
    train, test = partition_by_site(samples)
    assert len(train) + len(test) == 50
    assert {item["site"] for item in train}.isdisjoint(
        {item["site"] for item in test}
    )


def test_reject_unlabeled_or_too_small_corpus(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text("site,keyword,text,relevance,depth,uniqueness\n",
                    encoding="utf-8")
    with pytest.raises(ValueError, match="At least 40"):
        read_corpus(path)


def test_optional_spacy_trainer_and_inference(tmp_path):
    pytest.importorskip("spacy")
    from seo_fixer.content import analyze_audit
    from seo_fixer.core import Audit, extract_html
    from seo_fixer.training import apply_trained_model, train_quality

    path = tmp_path / "labels.csv"
    labeled_corpus(path)
    destination = tmp_path / "trained"
    metrics = train_quality(path, destination, epochs=1)
    assert metrics["heldout_examples"] >= 8
    assert set(metrics["heldout_metrics"]) == {"relevance", "depth", "uniqueness"}
    assert (destination / "evaluation.json").is_file()

    url = "https://example.com/"
    page = extract_html(url,
                        "<html><main><h1>Coworking</h1>"
                        "<p>Planning coworking offices for new teams.</p></main></html>")
    audit = Audit(url, [page])
    analyze_audit(audit, {url: ["coworking"]})
    apply_trained_model(audit, destination)
    predictions = page.content["experimental_model_probabilities"]
    assert all(0 <= score <= 1 for score in predictions.values())
    assert isinstance(page.content["quality_score"], int)
