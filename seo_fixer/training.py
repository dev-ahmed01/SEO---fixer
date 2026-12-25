"""Opt-in spaCy content classifier training from an explicitly labeled, licensed corpus.

No model is distributed or claimed to be trained by this project. Predictions from
trained models are experimental and kept distinct from heuristic SEO metrics.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from random import Random
from urllib.parse import urlsplit

LABELS = {"relevance": "RELEVANT", "depth": "DEEP", "uniqueness": "ORIGINAL"}


def read_corpus(path: str | Path) -> list[dict]:
    """CSV: site,keyword,text,relevance,depth,uniqueness. Scores are binary 0/1."""
    items: list[dict] = []
    with Path(path).open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        columns = {"site", "keyword", "text", *LABELS.keys()}
        if not columns <= set(reader.fieldnames or []):
            raise ValueError("Training CSV needs site,keyword,text,relevance,depth,uniqueness")
        for index, row in enumerate(reader, 1):
            if index > 50_000:
                raise ValueError("Corpus limit is 50,000 rows")
            site = (row["site"] or "").strip()
            keyword = (row["keyword"] or "").strip()
            body = (row["text"] or "").strip()
            if not site or not keyword or len(keyword) > 120 or not 50 <= len(body) <= 20_000:
                raise ValueError(f"Invalid site, keyword or text length at row {index}")
            try:
                classes = {label: int(row[label]) for label in LABELS}
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"Invalid labels at row {index}: expected binary 0/1") from exc
            if any(value not in {0, 1} for value in classes.values()):
                raise ValueError(f"Labels must be 0 or 1 at row {index}")
            items.append({"site": site, "keyword": keyword, "text": body, "labels": classes})
    if len(items) < 40:
        raise ValueError("At least 40 independently labeled examples are required")
    return items


def partition_by_site(items: list[dict], seed: int = 42) -> tuple[list[dict], list[dict]]:
    """Hold out whole sites to reduce train/test near-duplicate contamination."""
    sites: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        sites[item["site"]].append(item)
    if len(sites) < 5:
        raise ValueError("Training requires examples from at least five independent sites")
    site_names = sorted(sites)
    Random(seed).shuffle(site_names)
    count = max(1, round(len(site_names) * .2))
    test_sites = set(site_names[:count])
    train = [i for i in items if i["site"] not in test_sites]
    test = [i for i in items if i["site"] in test_sites]
    if min(len(train), len(test)) < 8:
        raise ValueError("Site holdout is too small; provide more independent examples")
    for label in LABELS:
        for section_name, section in (("train", train), ("test", test)):
            values = {item["labels"][label] for item in section}
            if values != {0, 1}:
                raise ValueError(f"Both classes for {label} are required in {section_name} split")
    return train, test


def model_text(item: dict) -> str:
    return f"TARGET: {item['keyword']}\nCONTENT: {item['text'][:12_000]}"


def train_quality(
    corpus: str | Path, output: str | Path, epochs: int = 8, seed: int = 42
) -> dict:
    """Trains and evaluates from user-provided annotations; never self-labels SEO results."""
    if not 1 <= epochs <= 50:
        raise ValueError("epochs must be between 1 and 50")
    try:
        import spacy
        from spacy.training import Example
        from spacy.util import minibatch
    except ImportError as exc:
        raise ValueError("Install training dependencies: pip install 'seo-fixer[nlp]'") from exc

    items = read_corpus(corpus)
    training, holdout = partition_by_site(items, seed)
    dest = Path(output)
    if dest.exists():
        raise ValueError("Model output already exists; choose a new directory")
    nlp = spacy.blank("en")
    pipe = nlp.add_pipe("textcat_multilabel")
    for category in LABELS.values():
        pipe.add_label(category)

    def to_example(item: dict):
        target = nlp.make_doc(model_text(item))
        return Example.from_dict(target, {
            "cats": {category: float(item["labels"][label]) for label, category in LABELS.items()}
        })

    training_examples = [to_example(item) for item in training]
    optimizer = nlp.initialize(get_examples=lambda: training_examples)
    random = Random(seed)
    for _ in range(epochs):
        random.shuffle(training_examples)
        for batch in minibatch(training_examples, size=8):
            nlp.update(batch, sgd=optimizer)

    evaluation = {}
    predicted = list(nlp.pipe((model_text(item) for item in holdout), batch_size=16))
    for label, category in LABELS.items():
        tp = fp = fn = 0
        for doc, item in zip(predicted, holdout):
            guess = doc.cats.get(category, 0) >= .5
            truth = bool(item["labels"][label])
            tp += int(guess and truth)
            fp += int(guess and not truth)
            fn += int(not guess and truth)
        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn) if tp + fn else 0
        evaluation[label] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(2 * precision * recall / (precision + recall), 3)
            if precision + recall else 0,
        }
    metrics = {
        "training_examples": len(training),
        "heldout_examples": len(holdout),
        "epochs": epochs, "seed": seed,
        "heldout_metrics": evaluation,
        "caveat": (
            "Experimental model trained on supplied subjective labels. "
            "Does not measure Google rankings or web-wide originality. "
            "Only use it after external validation and dataset provenance checks."
        ),
    }
    dest.mkdir(parents=True, exist_ok=False)
    nlp.to_disk(dest / "pipeline")
    (dest / "evaluation.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def apply_trained_model(audit, model_dir: str | Path) -> None:
    """Add clearly labeled experimental probabilities without replacing heuristic score."""
    try:
        import spacy
    except ImportError as exc:
        raise ValueError("Install inference dependencies: pip install 'seo-fixer[nlp]'") from exc
    directory = Path(model_dir)
    if not (directory / "evaluation.json").is_file():
        raise ValueError("Model directory needs evaluation.json from train-quality")
    pipeline = spacy.load(directory / "pipeline")
    if "textcat_multilabel" not in pipeline.pipe_names:
        raise ValueError("Model must contain a trained textcat_multilabel component")
    eligible = [p for p in audit.pages if p.content]
    inputs = [
        model_text({
            "keyword": next(iter(p.content.get("keywords", {})), "(no assigned keyword)"),
            "text": p.body_text,
        })
        for p in eligible
    ]
    for page, doc in zip(eligible, pipeline.pipe(inputs, batch_size=16)):
        page.content["experimental_model_probabilities"] = {
            label: round(doc.cats.get(category, 0), 3)
            for label, category in LABELS.items()
        }
        page.content["experimental_model_note"] = (
            "Predictions are model-specific probabilities, not Google SEO scores "
            "or independent plagiarism checks."
        )
