"""Optional *local* Transformer fine-tuning for keyword search-intent classification.

Trains only on authorized user-labeled examples; does not scrape SERPs or
automatically download pretrained models. Results are experimental.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from random import Random

LABELS = ("informational", "navigational", "commercial", "transactional")


def read_intent_labels(path: str | Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        if not {"site", "keyword", "intent"} <= set(reader.fieldnames or []):
            raise ValueError("Intent CSV requires site,keyword,intent")
        rows = []
        for i, row in enumerate(reader, 1):
            if i > 20000:
                raise ValueError("Intent dataset exceeds 20,000 examples")
            if row["intent"] not in LABELS or not 2 <= len(row["keyword"] or "") <= 160 or not row["site"]:
                raise ValueError(f"Invalid intent annotation on row {i}")
            rows.append({"site": row["site"], "keyword": row["keyword"], "intent": row["intent"]})
    if len(rows) < 60 or len({item["site"] for item in rows}) < 6:
        raise ValueError("Need 60 labeled queries from at least six independent sites")
    return rows


def _split_sites(rows: list[dict], seed: int):
    sites = sorted({row["site"] for row in rows})
    Random(seed).shuffle(sites)
    held = set(sites[:max(1, round(.25 * len(sites)))])
    training = [row for row in rows if row["site"] not in held]
    testing = [row for row in rows if row["site"] in held]
    if min(len(training), len(testing)) < 10:
        raise ValueError("Insufficient labeled holdout queries")
    for subset in (training, testing):
        if set(row["intent"] for row in subset) != set(LABELS):
            raise ValueError("All four intent labels must appear in training and holdout")
    return training, testing


def train_intent(
    corpus: str | Path, base_model: str | Path, output: str | Path,
    epochs: int = 2, seed: int = 42,
) -> dict:
    if not 1 <= epochs <= 10:
        raise ValueError("Training epochs must be 1–10")
    try:
        import torch
        from transformers import AutoTokenizer, AutoModelForSequenceClassification
        from sklearn.metrics import f1_score, accuracy_score
    except ImportError as exc:
        raise ValueError("Install model dependencies: pip install 'seo-fixer[transformers]'") from exc
    # Never auto-download arbitrary models. An operator must provision trusted weights.
    base = Path(base_model)
    if not base.is_dir():
        raise ValueError("base_model must be an existing local trusted Transformer checkpoint directory")
    rows = read_intent_labels(corpus)
    train, test = _split_sites(rows, seed)
    torch.manual_seed(seed)
    tokenizer = AutoTokenizer.from_pretrained(str(base), local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        str(base), num_labels=len(LABELS), ignore_mismatched_sizes=True,
        id2label=dict(enumerate(LABELS)),
        label2id={v: k for k, v in enumerate(LABELS)},
        local_files_only=True,
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=2e-5)
    model.train()
    for _ in range(epochs):
        random = Random(seed + _)
        shuffled = train[:]
        random.shuffle(shuffled)
        for offset in range(0, len(shuffled), 16):
            batch = shuffled[offset:offset + 16]
            encoded = tokenizer(
                [r["keyword"] for r in batch], padding=True, truncation=True,
                max_length=72, return_tensors="pt"
            )
            target = torch.tensor([LABELS.index(r["intent"]) for r in batch])
            output_batch = model(**encoded, labels=target)
            output_batch.loss.backward()
            optimizer.step()
            optimizer.zero_grad()
    model.eval()
    predicted, truth = [], []
    with torch.inference_mode():
        for offset in range(0, len(test), 16):
            batch = test[offset:offset + 16]
            encoded = tokenizer(
                [r["keyword"] for r in batch], padding=True, truncation=True,
                max_length=72, return_tensors="pt"
            )
            outputs = model(**encoded).logits
            predicted.extend(outputs.argmax(dim=1).tolist())
            truth.extend(LABELS.index(r["intent"]) for r in batch)
    metrics = {
        "training_examples": len(train), "test_examples": len(test),
        "accuracy": round(float(accuracy_score(truth, predicted)), 3),
        "macro_f1": round(float(f1_score(truth, predicted, average="macro", zero_division=0)), 3),
        "labels": list(LABELS), "seed": seed, "epochs": epochs,
        "scope": "Experimental keyword search-intent classifier, not ranking impact.",
    }
    dest = Path(output)
    if dest.exists():
        raise ValueError("Model destination exists")
    dest.mkdir(parents=True, exist_ok=False)
    tokenizer.save_pretrained(dest)
    model.save_pretrained(dest, safe_serialization=True)
    (dest / "evaluation.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def annotate_intent(audit, model_dir: str | Path) -> None:
    try:
        import torch
        from transformers import AutoTokenizer, AutoModelForSequenceClassification
    except ImportError as exc:
        raise ValueError("Install dependencies: pip install 'seo-fixer[transformers]'") from exc
    path = Path(model_dir)
    if not (path / "evaluation.json").is_file():
        raise ValueError("Intent model requires evaluation.json from train-intent")
    tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        str(path), local_files_only=True
    )
    model.eval()
    all_keywords = sorted({
        keyword for page in audit.pages if page.content
        for keyword in page.content.get("keywords", {})
    })
    inferred = {}
    with torch.inference_mode():
        for offset in range(0, len(all_keywords), 16):
            batch = all_keywords[offset:offset + 16]
            encoded = tokenizer(batch, padding=True, truncation=True, max_length=72,
                                return_tensors="pt")
            probabilities = torch.softmax(model(**encoded).logits, dim=-1).tolist()
            for keyword, probs in zip(batch, probabilities):
                winner = max(range(len(probs)), key=lambda i: probs[i])
                inferred[keyword] = {
                    "intent": LABELS[winner], "confidence": round(probs[winner], 3),
                    "experimental": True,
                }
    for page in audit.pages:
        if not page.content:
            continue
        relevant = {
            kw: inferred[kw] for kw in page.content.get("keywords", {}) if kw in inferred
        }
        if relevant:
            page.content["intent"] = relevant
            if (any(v["intent"] == "informational" and v["confidence"] >= .7
                    for v in relevant.values()) and page.content["word_count"] < 150):
                page.content.setdefault("suggestions", []).append(
                    "Review whether this page answers informational questions thoroughly."
                )
