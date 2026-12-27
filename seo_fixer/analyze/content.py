"""Explainable, lightweight content measurements. No untrained model is presented as ML."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import re
from statistics import mean

from seo_fixer.foundation.core import Audit, Page

WORD = re.compile(r"[\w]+(?:['’-][\w]+)*", re.UNICODE)
SENTENCE = re.compile(r"(?<=[.!?])\s+")
STOP = frozenset(("a an and are as at be been but by can did do does for from had has have"
                  " how if in into is it its of on or our that the their there these this"
                  " those to was were what when where which while who why will with you your"
                  " we they he she not no than then too very also more most").split())
MAX_TEXT = 100_000


def words(value: str) -> list[str]:
    return [m.group(0).casefold() for m in WORD.finditer(value)]


def sentence_sizes(text: str) -> list[int]:
    return [len(words(s)) for s in SENTENCE.split(text) if words(s)]


class LanguageProcessor:
    """The spaCy pipeline is optional; NER is only reported if a trained model supplies it."""
    def __init__(self, backend: str = "basic", model: str = "en_core_web_sm"):
        self.backend = backend
        self.nlp = None
        self.has_ner = False
        if backend == "spacy":
            try:
                import spacy
            except ImportError as exc:
                raise ValueError("spaCy is not installed; use pip install 'seo-fixer[nlp]'") from exc
            try:
                self.nlp = spacy.load(model)
            except OSError as exc:
                raise ValueError(
                    f"spaCy model {model!r} unavailable; install with python -m spacy download {model}"
                ) from exc
            self.has_ner = "ner" in self.nlp.pipe_names
            if not any(name in self.nlp.pipe_names for name in ("parser", "senter", "sentencizer")):
                self.nlp.add_pipe("sentencizer")
        elif backend != "basic":
            raise ValueError("NLP backend must be 'basic' or 'spacy'")

    def metrics(self, text: str) -> tuple[list[int], int | None, float | None]:
        if self.nlp is None:
            return sentence_sizes(text), None, None
        # Split long inputs into safe-sized chunks for typical statistical model limits.
        sizes: list[int] = []
        entities = 0
        entity_tokens = 0
        for offset in range(0, len(text), 40_000):
            doc = self.nlp(text[offset:offset + 40_000])
            sizes.extend(sum(1 for token in sentence if token.is_alpha) for sentence in doc.sents)
            if self.has_ner:
                entities += len(doc.ents)
                entity_tokens += sum(len(ent) for ent in doc.ents)
        count = len(words(text))
        return [x for x in sizes if x], (
            entities if self.has_ner else None
        ), (round(entity_tokens / count, 3) if self.has_ner and count else None)


def _keyword_presence(tokens: list[str], phrase: str) -> int:
    target = words(phrase)
    if not target or len(target) > len(tokens):
        return 0
    width = len(target)
    return sum(tokens[pos:pos + width] == target for pos in range(len(tokens) - width + 1))


def _bounded(value: float, lo: float = 0, hi: float = 1) -> float:
    return min(hi, max(lo, value))


def analyze_audit(
    audit: Audit,
    keyword_map: dict[str, list[str]] | None = None,
    backend: str = "basic",
    model: str = "en_core_web_sm",
) -> None:
    """Mutate Page.content with metrics, heuristics and same-crawl repetition estimates."""
    processor = LanguageProcessor(backend, model)
    targets = keyword_map or {}
    eligible = [
        p for p in audit.pages
        if 200 <= p.status < 300 and "html" in p.content_type.lower() and not p.error
    ]
    paragraph_freq: Counter[str] = Counter()
    signatures: dict[str, list[Page]] = defaultdict(list)

    for p in eligible:
        text = p.body_text[:MAX_TEXT]
        tokens = words(text)
        meaningful = [t for t in tokens if t not in STOP and len(t) > 2]
        sizes, entities, entity_ratio = processor.metrics(text)
        paragraphs = [v.strip() for v in p.paragraphs if len(words(v)) >= 8]
        p_hashes = [
            hashlib.sha256(" ".join(words(v)).encode("utf-8")).hexdigest() for v in paragraphs
        ]
        paragraph_freq.update(set(p_hashes))  # Count unique presence by page, not occurrences.
        signature = hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()
        if tokens:
            signatures[signature].append(p)
        keys = list(dict.fromkeys(targets.get(p.url, targets.get(p.final_url, []))))
        key_metrics = {}
        for phrase in keys:
            phrase = phrase.strip()
            if not phrase or len(phrase) > 120 or len(words(phrase)) > 8:
                continue
            hits = _keyword_presence(tokens, phrase)
            key_metrics[phrase] = {
                "occurrences": hits,
                "density_percent": round(100 * hits * len(words(phrase)) / max(1, len(tokens)), 2),
                "in_title": bool(_keyword_presence(words(p.title), phrase)),
                "in_h1": any(_keyword_presence(words(h), phrase) for h in p.h1),
                "in_description": bool(_keyword_presence(words(p.description), phrase)),
            }
        heading_levels = [int(v.get("level", 0)) for v in p.headings]
        heading_jumps = sum(
            b > a + 1 for a, b in zip(heading_levels, heading_levels[1:])
            if a > 0 and b > 0
        )
        frequency = Counter(meaningful)
        ratio = len(set(meaningful[:200])) / max(1, len(meaningful[:200]))
        p.content = {
            "method": "explainable_heuristics",
            "nlp_backend": backend,
            "word_count": len(tokens),
            "sentence_count": len(sizes),
            "average_sentence_words": round(mean(sizes), 1) if sizes else 0,
            "lexical_diversity_sample": round(ratio, 3),
            "named_entities": entities,
            "named_entity_token_ratio": entity_ratio,
            "text_html_ratio": round(p.text_html_ratio, 3),
            "heading_counts": {f"h{i}": heading_levels.count(i) for i in range(1, 7)},
            "heading_level_jumps": heading_jumps,
            "elements": p.elements.copy(),
            "long_paragraphs": sum(len(words(v)) > 180 for v in p.paragraphs),
            "top_terms": [word for word, _ in frequency.most_common(25)],
            "keywords": key_metrics,
            "boilerplate_ratio": 0.0,
            "uniqueness_proxy": 1.0,
            "exact_duplicate_urls": [],
            "quality_score": None,
            "score_details": {},
            "_paragraph_hashes": p_hashes,
            "_paragraph_words": [len(words(v)) for v in paragraphs],
        }
    for p in eligible:
        c = p.content
        hashes = c.pop("_paragraph_hashes")
        lengths = c.pop("_paragraph_words")
        repeated = sum(length for h, length in zip(hashes, lengths) if paragraph_freq[h] > 1)
        total = sum(lengths)
        boilerplate = repeated / total if total else 0
        same_pages = signatures.get(
            hashlib.sha256(" ".join(words(p.body_text[:MAX_TEXT])).encode("utf-8")).hexdigest(), []
        )
        duplicates = [q.url for q in same_pages if q.url != p.url]
        unique = 0 if duplicates else 1 - boilerplate
        c["boilerplate_ratio"] = round(boilerplate, 3)
        c["uniqueness_proxy"] = round(_bounded(unique), 3)
        c["exact_duplicate_urls"] = duplicates[:20]
        wc = c["word_count"]
        depth = _bounded(wc / 400)
        structure = _bounded(
            .40 * int(c["heading_counts"]["h2"] > 0)
            + .35 * int(c["elements"].get("paragraphs", 0) >= 3)
            + .25 * int(c["long_paragraphs"] == 0 and c["heading_level_jumps"] == 0)
        )
        avg_sentence = c["average_sentence_words"]
        readability = 1 if 8 <= avg_sentence <= 28 else (
            .65 if 4 <= avg_sentence <= 36 else .30
        )
        originality = .3 if duplicates else (.5 + .5 * unique)
        details = {
            "depth": round(depth * 100),
            "structure": round(structure * 100),
            "readability": round(readability * 100),
            "within_site_originality_proxy": round(originality * 100),
        }
        keyword_signals = list(c["keywords"].values())
        if keyword_signals:
            relevance = max(
                (.35 * int(v["in_title"]) + .30 * int(v["in_h1"])
                 + .35 * int(v["occurrences"] > 0))
                for v in keyword_signals
            )
            details["target_keyword_signals"] = round(relevance * 100)
        c["score_details"] = details
        c["quality_score"] = round(sum(details.values()) / len(details))
        c["suggestions"] = suggestions(p)


def suggestions(page: Page) -> list[str]:
    c = page.content
    if not c:
        return []
    result: list[str] = []
    if c["word_count"] < 150:
        result.append("Review whether this page answers its visitor's intent in enough detail; short pages are not inherently bad.")
    if c["heading_counts"]["h2"] == 0 and c["word_count"] >= 300:
        result.append("Consider descriptive H2 subheadings to make longer content easier to navigate.")
    if c["long_paragraphs"]:
        result.append("Break up very long paragraphs where that improves readability.")
    if c["heading_level_jumps"]:
        result.append("Check heading order for skipped levels.")
    if c["exact_duplicate_urls"]:
        result.append("Investigate identical text on other crawled URLs and consolidate only when appropriate.")
    if c["boilerplate_ratio"] > .6:
        result.append("A large share of paragraphs is repeated across crawled pages; assess whether unique page-specific information is sufficient.")
    for kw, info in c["keywords"].items():
        if not info["in_title"]:
            result.append(f"Review whether the title should clearly reference target keyword: {kw}.")
        if not info["occurrences"]:
            result.append(f"Review whether the content covers the intended topic: {kw}.")
        if info["density_percent"] >= 5 and info["occurrences"] >= 5:
            result.append(f"Review repetitive use of '{kw}'; natural language matters more than keyword density.")
    return result[:12]
