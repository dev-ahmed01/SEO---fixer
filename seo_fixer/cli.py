"""CLI for crawling, deterministic content analysis, and opt-in SERP comparisons."""
from __future__ import annotations

import argparse
import asyncio
import csv
from dataclasses import asdict
import os
from pathlib import Path

from .competitors import compare_competitors, legacy_google_results, read_serp_csv
from .content import analyze_audit
from .core import normalize_url
from .crawler import CrawlConfig, Crawler, USER_AGENT
from .detectors import RULES, detect
from .report import export
from .training import apply_trained_model, train_quality


def read_keyword_map(path: Path) -> dict[str, list[str]]:
    """CSV: url,keyword. URLs must match normalized crawled URLs."""
    result: dict[str, list[str]] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not {"url", "keyword"} <= set(reader.fieldnames or []):
            raise ValueError("Keyword CSV requires columns: url,keyword")
        for index, row in enumerate(reader, 1):
            if index > 5000:
                raise ValueError("Keyword CSV cannot exceed 5000 rows")
            url = normalize_url(row["url"] or "")
            phrase = (row["keyword"] or "").strip()
            if not 1 <= len(phrase) <= 120:
                raise ValueError(f"Invalid keyword length at row {index}")
            result.setdefault(url, [])
            if phrase not in result[url]:
                result[url].append(phrase)
            if len(result[url]) > 10:
                raise ValueError("No more than 10 assigned keywords per URL")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seo-fixer", description="Technical SEO and content auditor")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list-detectors", help="List all supported detector IDs")
    crawl = sub.add_parser("crawl", help="Crawl and audit a website")
    crawl.add_argument("url", help="Absolute http(s) starting URL")
    crawl.add_argument("--max-pages", type=int, default=100)
    crawl.add_argument("--max-depth", type=int, default=3)
    crawl.add_argument("--concurrency", type=int, default=3)
    crawl.add_argument("--delay", type=float, default=1.0)
    crawl.add_argument("--timeout", type=float, default=15.0)
    crawl.add_argument("--user-agent", default=USER_AGENT)
    crawl.add_argument("--render-js", action="store_true")
    crawl.add_argument("--check-external", action="store_true")
    crawl.add_argument("--external-limit", type=int, default=50)
    crawl.add_argument("--allow-private", action="store_true")
    crawl.add_argument("--detectors", help="Comma-separated rule IDs (default: all)")
    crawl.add_argument("--output", type=Path, default=Path("reports/audit"))
    crawl.add_argument("--keyword", action="append", default=[], help="Target keyword for start URL; repeatable")
    crawl.add_argument("--keyword-map", type=Path, help="CSV with url,keyword for specific pages")
    crawl.add_argument("--nlp", choices=["basic", "spacy"], default="basic",
                       help="NLP engine; spaCy requires a separately installed language model")
    crawl.add_argument("--spacy-model", default="en_core_web_sm",
                       help="Installed spaCy pipeline name, used only with --nlp spacy")
    source = crawl.add_mutually_exclusive_group()
    source.add_argument("--serp-file", type=Path,
                        help="Optional competitor CSV: keyword,url,rank (ranks are user-provided)")
    source.add_argument("--legacy-google-serp", action="store_true",
                        help="Existing Google Custom Search JSON API accounts only; sunset 2027-01-01")
    crawl.add_argument("--competitors-per-keyword", type=int, default=3)
    crawl.add_argument("--quality-model", type=Path, help="Previously trained experimental spaCy model directory")
    train = sub.add_parser("train-quality", help="Train an experimental model from an annotated content corpus")
    train.add_argument("--corpus", type=Path, required=True, help="CSV: site,keyword,text,relevance,depth,uniqueness")
    train.add_argument("--output", type=Path, required=True, help="New model directory (cannot overwrite)")
    train.add_argument("--epochs", type=int, default=8)
    train.add_argument("--seed", type=int, default=42)
    return parser


async def _execute(args, requested: set[str] | None) -> tuple[dict, int]:
    cfg = CrawlConfig(
        start_url=args.url, max_pages=args.max_pages, max_depth=args.max_depth,
        concurrency=args.concurrency, delay=args.delay, timeout=args.timeout,
        user_agent=args.user_agent, render_js=args.render_js,
        check_external=args.check_external, external_limit=args.external_limit,
        allow_private=args.allow_private,
    )
    if not 1 <= args.competitors_per_keyword <= 5:
        raise ValueError("competitors-per-keyword must be 1 to 5")
    targets = read_keyword_map(args.keyword_map) if args.keyword_map else {}
    if args.keyword:
        targets.setdefault(cfg.start_url, [])
        for kw in args.keyword:
            if not 1 <= len(kw.strip()) <= 120:
                raise ValueError("Keyword must have 1-120 characters")
            if kw.strip() not in targets[cfg.start_url]:
                targets[cfg.start_url].append(kw.strip())
    if len(set(k.casefold() for keys in targets.values() for k in keys)) > 10 and args.legacy_google_serp:
        raise ValueError("Legacy Google provider accepts at most 10 target keywords")
    audit = await Crawler(cfg).crawl()
    analyze_audit(audit, targets, backend=args.nlp, model=args.spacy_model)
    if args.quality_model:
        apply_trained_model(audit, args.quality_model)

    comparisons: list[dict] = []
    if args.serp_file or args.legacy_google_serp:
        if not targets:
            raise ValueError("Competitor comparisons require --keyword and/or --keyword-map")
        if args.serp_file:
            results = read_serp_csv(args.serp_file)
        else:
            results = await legacy_google_results(
                [kw for keys in targets.values() for kw in keys],
                os.environ.get("GOOGLE_CSE_API_KEY", ""),
                os.environ.get("GOOGLE_CSE_ID", ""),
            )
        comparisons = await compare_competitors(
            audit, results, delay=max(cfg.delay, 1.0),
            allow_private=cfg.allow_private,
            per_keyword=args.competitors_per_keyword,
        )
    issues = detect(audit, requested)
    # Do not store credentials in outputs; only non-sensitive source descriptions.
    settings = {
        **{key: value for key, value in asdict(cfg).items() if key != "start_url"},
        "nlp": args.nlp,
        "quality_model_used": bool(args.quality_model),
        "spacy_model": args.spacy_model if args.nlp == "spacy" else None,
        "serp_source": ("manual_csv" if args.serp_file else
                        "legacy_google" if args.legacy_google_serp else "none"),
        "assigned_page_count": len(targets),
    }
    summary = export(audit, issues, args.output, settings=settings, comparisons=comparisons)
    return summary, len(comparisons)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "train-quality":
        try:
            metrics = train_quality(args.corpus, args.output, args.epochs, args.seed)
        except (ValueError, RuntimeError, OSError) as exc:
            parser.exit(2, f"SEO Fixer error: {exc}\n")
        print(f"Trained experimental spaCy model with {metrics['training_examples']} examples; " +
              f"held out {metrics['heldout_examples']} examples.")
        print(f"Evaluation saved to {args.output / 'evaluation.json'}")
        return 0
    if args.command == "list-detectors":
        for code, (severity, _) in sorted(RULES.items()):
            print(f"{code:28} {severity}")
        return 0
    requested = None
    if args.detectors:
        requested = {p.strip() for p in args.detectors.split(",") if p.strip()}
        unknown = requested - RULES.keys()
        if unknown:
            parser.error("Unknown detectors: " + ", ".join(sorted(unknown)))
    try:
        summary, compared = asyncio.run(_execute(args, requested))
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(2, f"SEO Fixer error: {exc}\n")
    print(f"Crawled {summary['total_pages']} URLs; {summary['total_issues']} findings.")
    print(f"Analyzed {summary['content_pages']} content pages; {compared} competitor keyword comparisons.")
    print(f"Reports saved to {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
