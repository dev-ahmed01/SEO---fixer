"""SEO Fixer CLI: crawling, graph/performance/mobile, and opt-in research models."""
from __future__ import annotations

import argparse
import asyncio
import csv
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys

from seo_fixer.detect.advanced import append_technical_summary, save_technical, technical_issues
from seo_fixer.research.anomalies import isolate_page_outliers, history_regressions, anomaly_issues
from seo_fixer.research.competitors import compare_competitors, legacy_google_results, read_serp_csv
from seo_fixer.analyze.content import analyze_audit
from seo_fixer.foundation.core import Issue, normalize_url
from seo_fixer.crawl.crawler import CrawlConfig, Crawler, USER_AGENT
from seo_fixer.detect.detectors import RULES, detect
from seo_fixer.reporting.history import store_run
from seo_fixer.research.intent import annotate_intent, train_intent
from seo_fixer.research.learning import priority_from_report, read_priority_csv, train_importance
from seo_fixer.analyze.links import graph_issues, link_graph
from seo_fixer.crawl.log_analysis import analyze_log_file
from seo_fixer.analyze.mobile import check_mobile
from seo_fixer.analyze.performance import pagespeed_for_pages
from seo_fixer.research.rank_study import ranking_research
from seo_fixer.reporting.recommendations import export_proposals, prioritize_fixes
from seo_fixer.reporting.report import export
from seo_fixer.foundation.structured_data import structured_data_issues
from seo_fixer.research.training import apply_trained_model, train_quality


def read_keyword_map(path: Path) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not {"url", "keyword"} <= set(reader.fieldnames or []):
            raise ValueError("Keyword CSV requires columns url,keyword")
        for index, row in enumerate(reader, 1):
            if index > 5000:
                raise ValueError("Keyword CSV cannot exceed 5000 rows")
            url = normalize_url(row["url"] or "")
            phrase = (row["keyword"] or "").strip()
            if not 1 <= len(phrase) <= 120:
                raise ValueError(f"Invalid keyword length on row {index}")
            result.setdefault(url, [])
            if phrase not in result[url]:
                result[url].append(phrase)
            if len(result[url]) > 10:
                raise ValueError("At most 10 target keywords per URL")
    return result


def read_traffic(path: Path) -> dict[str, float]:
    import math
    scores = {}
    with path.open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        if not {"url", "previous_sessions"} <= set(reader.fieldnames or []):
            raise ValueError("Traffic CSV needs url,previous_sessions")
        for index, row in enumerate(reader, 1):
            if index > 100_000:
                raise ValueError("Traffic CSV too large")
            url = normalize_url(row["url"] or "")
            score = float(row["previous_sessions"])
            if not math.isfinite(score) or score < 0:
                raise ValueError("Traffic must be finite and nonnegative")
            scores[url] = score
    return scores


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seo-fixer", description="SEO audit and research toolkit")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list-detectors", help="List supported issue rules")

    crawl = sub.add_parser("crawl", help="Crawl, analyze and export a bounded website audit")
    crawl.add_argument("url")
    crawl.add_argument("--max-pages", type=int, default=100)
    crawl.add_argument("--max-depth", type=int, default=3)
    crawl.add_argument("--concurrency", type=int, default=3)
    crawl.add_argument("--delay", type=float, default=1)
    crawl.add_argument("--timeout", type=float, default=15)
    crawl.add_argument("--user-agent", default=USER_AGENT)
    crawl.add_argument("--render-js", action="store_true")
    crawl.add_argument("--check-external", action="store_true")
    crawl.add_argument("--external-limit", type=int, default=50)
    crawl.add_argument("--allow-private", action="store_true")
    crawl.add_argument("--detectors", help="Comma-separated rule IDs (default all)")
    crawl.add_argument("--output", type=Path, default=Path("reports/audit"))
    crawl.add_argument("--keyword", action="append", default=[])
    crawl.add_argument("--keyword-map", type=Path)
    crawl.add_argument("--nlp", choices=["basic", "spacy"], default="basic")
    crawl.add_argument("--spacy-model", default="en_core_web_sm")
    crawl.add_argument("--quality-model", type=Path)
    crawl.add_argument("--intent-model", type=Path)
    source = crawl.add_mutually_exclusive_group()
    source.add_argument("--serp-file", type=Path)
    source.add_argument("--legacy-google-serp", action="store_true")
    crawl.add_argument("--competitors-per-keyword", type=int, default=3)

    crawl.add_argument("--sitemap-mode", choices=["none", "generic", "wordpress"], default="none", help="Optional robots-aware XML sitemap seeds")
    crawl.add_argument("--priority-file", type=Path, help="Precomputed URL priority CSV from previous crawl")
    crawl.add_argument("--pagespeed", action="store_true", help="Sample Google PageSpeed Insights")
    crawl.add_argument("--pagespeed-limit", type=int, default=3)
    crawl.add_argument("--pagespeed-strategy", choices=["mobile", "desktop", "both"], default="mobile")
    crawl.add_argument("--mobile-check", action="store_true", help="Optional Playwright mobile/desktop parity")
    crawl.add_argument("--mobile-limit", type=int, default=3)
    crawl.add_argument("--graph-limit", type=int, default=800)
    crawl.add_argument("--history-db", type=Path, help="Append metrics to SQLite crawl history")
    crawl.add_argument("--ml-anomalies", action="store_true",
                       help="Requires sklearn; flag page outliers and previous-run regressions")
    crawl.add_argument("--traffic-file", type=Path,
                       help="Optional historical traffic CSV for issue triage; never for rank prediction")

    train = sub.add_parser("train-quality", help="Train experimental spaCy quality model")
    train.add_argument("--corpus", required=True, type=Path)
    train.add_argument("--output", required=True, type=Path)
    train.add_argument("--epochs", type=int, default=8)
    train.add_argument("--seed", type=int, default=42)

    importance = sub.add_parser("train-importance", help="Train LightGBM on *future* traffic labels")
    importance.add_argument("--csv", required=True, type=Path)
    importance.add_argument("--output", required=True, type=Path)

    priority = sub.add_parser("score-importance", help="Create crawl priority file from previous audit")
    priority.add_argument("--report", required=True, type=Path, help="Prior summary.json")
    priority.add_argument("--model", required=True, type=Path)
    priority.add_argument("--output", required=True, type=Path)

    intent = sub.add_parser("train-intent", help="Fine-tune a trusted local Transformer checkpoint")
    intent.add_argument("--csv", required=True, type=Path)
    intent.add_argument("--base-model", required=True, type=Path)
    intent.add_argument("--output", required=True, type=Path)
    intent.add_argument("--epochs", type=int, default=2)

    ranking = sub.add_parser("ranking-study", help="Offline non-causal associations")
    ranking.add_argument("--csv", required=True, type=Path)
    ranking.add_argument("--output", required=True, type=Path)

    logs = sub.add_parser("analyze-logs", help="Analyze Apache/Nginx access logs locally without storing IPs")
    logs.add_argument("--log-file", required=True, type=Path)
    logs.add_argument("--site-url", required=True)
    logs.add_argument("--crawl-summary", type=Path)
    logs.add_argument("--format", choices=["auto", "combined", "jsonl"], default="auto")
    logs.add_argument("--max-lines", type=int, default=1_000_000)
    logs.add_argument("--output", required=True, type=Path)

    dash = sub.add_parser("dashboard", help="Launch local read-only Streamlit UI")
    dash.add_argument("--reports-dir", default="reports", type=Path)
    dash.add_argument("--history-db", type=Path)

    ev = sub.add_parser(
        "evaluate",
        help="Score offline detectors against the synthetic ground-truth corpus")
    ev.add_argument("--sites", type=int, default=100,
                    help="Number of synthetic corpus sites to generate")
    ev.add_argument("--seed", type=int, default=20251227)
    ev.add_argument("--output", type=Path, default=Path("reports/evaluation"))
    ev.add_argument("--baseline", type=Path,
                    help="Baseline evaluation.json to compare against")
    ev.add_argument("--tolerance", type=float, default=0.0,
                    help="Allowed metric drop before a baseline comparison fails")
    ev.add_argument("--check", action="store_true",
                    help="Exit non-zero if the run regresses against --baseline")
    ev.add_argument("--update-baseline", action="store_true",
                    help="Write this run's evaluation.json to --baseline")

    cat = sub.add_parser(
        "catalog", help="Show the technical-SEO issue catalog (categories, major/minor)")
    cat.add_argument("--category", help="Filter to one category id")
    cat.add_argument("--impact", choices=["major", "minor"])
    cat.add_argument("--status", choices=["implemented", "planned"])
    cat.add_argument("--severity", choices=["high", "medium", "low", "info"])
    cat.add_argument("--format", choices=["table", "json", "markdown"], default="table")
    cat.add_argument("--output", type=Path, help="Write the result to a file instead of stdout")
    return parser


async def _execute(args, enabled: set[str] | None) -> tuple[dict, int]:
    priorities = read_priority_csv(args.priority_file) if args.priority_file else None
    config = CrawlConfig(
        start_url=args.url, max_pages=args.max_pages, max_depth=args.max_depth,
        concurrency=args.concurrency, delay=args.delay, timeout=args.timeout,
        user_agent=args.user_agent, render_js=args.render_js,
        check_external=args.check_external, external_limit=args.external_limit,
        allow_private=args.allow_private, priority_scores=priorities,
        sitemap_mode=args.sitemap_mode,
    )
    if not 1 <= args.competitors_per_keyword <= 5 or not 1 <= args.graph_limit <= 5000:
        raise ValueError("Invalid competitors-per-keyword or graph-limit")
    if not 0 <= args.pagespeed_limit <= 25 or not 0 <= args.mobile_limit <= 20:
        raise ValueError("Invalid PageSpeed or mobile sample limit")
    targets = read_keyword_map(args.keyword_map) if args.keyword_map else {}
    if args.keyword:
        targets.setdefault(config.start_url, [])
        for kw in args.keyword:
            if not 1 <= len(kw.strip()) <= 120:
                raise ValueError("Keyword must be between 1 and 120 characters")
            if kw.strip() not in targets[config.start_url]:
                targets[config.start_url].append(kw.strip())
    if args.legacy_google_serp and len({
        kw.casefold() for values in targets.values() for kw in values
    }) > 10:
        raise ValueError("At most 10 unique keywords for legacy Google SERP")

    audit = await Crawler(config).crawl()
    analyze_audit(audit, targets, backend=args.nlp, model=args.spacy_model)
    if args.quality_model:
        apply_trained_model(audit, args.quality_model)
    if args.intent_model:
        annotate_intent(audit, args.intent_model)

    comparisons = []
    if args.serp_file or args.legacy_google_serp:
        if not targets:
            raise ValueError("Competitor comparison needs target keywords")
        results = (
            read_serp_csv(args.serp_file)
            if args.serp_file else await legacy_google_results(
                [kw for values in targets.values() for kw in values],
                os.environ.get("GOOGLE_CSE_API_KEY", ""),
                os.environ.get("GOOGLE_CSE_ID", ""),
            )
        )
        comparisons = await compare_competitors(
            audit, results, delay=max(config.delay, 1),
            allow_private=config.allow_private,
            per_keyword=args.competitors_per_keyword,
        )

    graph = link_graph(audit)
    successful = [p.url for p in audit.pages if p.status == 200 and "html" in p.content_type]
    if config.start_url in successful:
        successful.remove(config.start_url)
        successful.insert(0, config.start_url)
    performance = await pagespeed_for_pages(
        successful, args.pagespeed_strategy, os.environ.get("PAGESPEED_API_KEY", ""),
        args.pagespeed_limit, allow_private=config.allow_private
    ) if args.pagespeed else []
    mobile = await check_mobile(
        successful, args.mobile_limit, allow_private=config.allow_private
    ) if args.mobile_check else []

    outliers = isolate_page_outliers(audit) if args.ml_anomalies else []
    regressions = (
        history_regressions(audit, str(args.history_db))
        if args.ml_anomalies and args.history_db and args.history_db.is_file() else []
    )

    issues = (
        detect(audit, enabled)
        + structured_data_issues(audit, enabled)
        + graph_issues(audit, graph, enabled)
        + technical_issues(performance, mobile, enabled)
        + [i for i in anomaly_issues(outliers, regressions)
           if enabled is None or i.code in enabled]
    )
    issues.sort(key=lambda i: (
        -{"high": 4, "medium": 3, "low": 2, "info": 1}.get(i.severity, 0),
        i.code, i.url
    ))
    # Optional, read-only traffic input affects issue order only.
    traffic = read_traffic(args.traffic_file) if args.traffic_file else {}
    recommendations = prioritize_fixes(issues, graph, traffic=traffic)
    settings = {
        **{k: v for k, v in asdict(config).items() if k not in ("start_url", "priority_scores")},
        "priority_file_used": bool(priorities), "nlp": args.nlp,
        "quality_model_used": bool(args.quality_model),
        "intent_model_used": bool(args.intent_model),
        "serp_source": "csv" if args.serp_file else "legacy_google" if args.legacy_google_serp else "none",
        "pagespeed_enabled": args.pagespeed, "mobile_check_enabled": args.mobile_check,
        "ml_anomalies_enabled": args.ml_anomalies,
    }
    summary = export(audit, issues, args.output, settings=settings, comparisons=comparisons)
    save_technical(args.output, graph, performance, mobile, graph_limit=args.graph_limit)
    append_technical_summary(args.output, graph, performance, mobile)
    export_proposals(recommendations, args.output / "fix_proposals.json")
    (args.output / "anomalies.json").write_text(json.dumps({
        "outliers": outliers, "regressions": regressions,
        "notes": "Anomalies are statistical flags requiring human review.",
    }, indent=2), encoding="utf-8")
    if args.history_db:
        store_run(args.history_db, summary, graph, performance, mobile)
    return summary, len(comparisons)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "list-detectors":
        for code, (severity, _) in sorted(RULES.items()):
            print(f"{code:30} {severity}")
        return 0
    # 'catalog' and 'evaluate' are handled below, after the help-only early commands.
    if args.command == "dashboard":
        try:
            import streamlit  # noqa: F401
        except ImportError:
            parser.exit(2, "Install dashboard: pip install 'seo-fixer[dashboard]'\n")
        env = os.environ.copy()
        env["SEO_FIXER_REPORT_DIR"] = str(args.reports_dir.resolve())
        if args.history_db:
            env["SEO_FIXER_HISTORY_DB"] = str(args.history_db.resolve())
        return subprocess.call([
            sys.executable, "-m", "streamlit", "run",
            str(Path(__file__).parent / "reporting" / "dashboard.py"),
            "--server.headless", "true",
        ], env=env)
    if args.command == "catalog":
        from . import catalog as issue_catalog
        if args.category and args.category not in issue_catalog.CATEGORIES:
            parser.error("Unknown category: " + args.category + " (see "
                         + ", ".join(issue_catalog.CATEGORIES) + ")")
        if args.format == "json":
            if any([args.category, args.impact, args.status, args.severity]):
                selected = issue_catalog.filter_entries(
                    category=args.category, impact=args.impact,
                    status=args.status, severity=args.severity)
                text = json.dumps([e.to_dict() for e in selected], indent=2)
            else:
                text = json.dumps(issue_catalog.to_dict(), indent=2)
        elif args.format == "markdown":
            text = issue_catalog.to_markdown()
        else:
            entries = issue_catalog.filter_entries(
                category=args.category, impact=args.impact,
                status=args.status, severity=args.severity)
            rows = [f"{e.id:34} {e.category:22} {e.severity:7} {e.impact:6} {e.status}"
                    for e in entries]
            s = issue_catalog.summary()
            text = (f"{'ID':34} {'CATEGORY':22} {'SEVER':7} {'IMPACT':6} STATUS\n"
                    + "\n".join(rows)
                    + f"\n\n{len(entries)} shown · {s['total']} total "
                      f"({s['implemented']} implemented, {s['planned']} planned; "
                      f"{s['major']} major, {s['minor']} minor)")
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(text + "\n", encoding="utf-8")
            print(f"Catalog written to {args.output.resolve()}")
        else:
            print(text)
        return 0

    if args.command == "evaluate":
        from seo_fixer.quality.corpus import build_corpus
        from seo_fixer.quality.evaluation import evaluate, regressions, write_reports
        if args.sites < 1:
            parser.error("--sites must be positive")
        result = evaluate(build_corpus(args.sites, args.seed))
        current = result.to_dict()
        # Read any baseline BEFORE writing reports: the report path and the baseline
        # path may overlap (e.g. --baseline pointing at the output dir), and writing
        # first would clobber the baseline and make the comparison a no-op self-check.
        baseline = None
        report_json = (args.output / "evaluation.json").resolve()
        if args.baseline and not args.update_baseline:
            if args.baseline.resolve() == report_json:
                parser.exit(2, "SEO Fixer error: --baseline must not be the report output "
                               "evaluation.json; writing the report would overwrite it. "
                               "Use a separate --baseline path.\n")
            if not args.baseline.is_file():
                parser.exit(2, f"SEO Fixer error: baseline not found: {args.baseline}\n")
            baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        paths = write_reports(result, args.output)
        micro, macro = current["micro"], current["macro"]
        print(f"Evaluated {current['sites']} sites / {current['pages']} pages "
              f"over {current['evaluable_codes']} offline detectors.")
        print(f"Micro P/R/F1: {micro['precision']:.4f} / {micro['recall']:.4f} "
              f"/ {micro['f1']:.4f}  (TP {micro['tp']}, FP {micro['fp']}, FN {micro['fn']})")
        print(f"Macro P/R/F1: {macro['precision']:.4f} / {macro['recall']:.4f} "
              f"/ {macro['f1']:.4f}  over {macro['codes']} active codes")
        print(f"Report: {paths['markdown'].resolve()}")
        if args.update_baseline:
            if not args.baseline:
                parser.error("--update-baseline requires --baseline")
            args.baseline.parent.mkdir(parents=True, exist_ok=True)
            args.baseline.write_text(json.dumps(current, indent=2), encoding="utf-8")
            print(f"Baseline written to {args.baseline.resolve()}")
            return 0
        if baseline is not None:
            found = regressions(current, baseline, args.tolerance)
            if found:
                print("Regressions vs baseline:")
                for line in found:
                    print(f"  - {line}")
                if args.check:
                    return 1
            else:
                print("No regressions vs baseline.")
        return 0

    try:
        if args.command == "analyze-logs":
            result = analyze_log_file(
                args.log_file, args.site_url, args.output,
                crawl_summary=args.crawl_summary,
                log_format=args.format, max_lines=args.max_lines,
            )
            print(json.dumps({"accepted": result["accepted_requests"],
                              "agent_claims": result["agent_claims"],
                              "output": str(args.output.resolve())}, indent=2))
            return 0
        if args.command == "train-quality":
            m = train_quality(args.corpus, args.output, args.epochs, args.seed)
        elif args.command == "train-importance":
            m = train_importance(args.csv, args.output)
        elif args.command == "score-importance":
            m = {"urls": len(priority_from_report(args.report, args.model, args.output))}
        elif args.command == "train-intent":
            m = train_intent(args.csv, args.base_model, args.output, args.epochs)
        elif args.command == "ranking-study":
            m = ranking_research(args.csv, args.output)
        else:
            enabled = None
            if args.detectors:
                enabled = {part.strip() for part in args.detectors.split(",") if part.strip()}
                unknown = enabled - RULES.keys()
                if unknown:
                    parser.error("Unknown detectors: " + ", ".join(sorted(unknown)))
            result, compared = asyncio.run(_execute(args, enabled))
            print(f"Crawled {result['total_pages']} pages, found {result['total_issues']} issues.")
            print(f"Content pages: {result['content_pages']}; keyword comparisons: {compared}")
            print(f"Reports saved to {args.output.resolve()}")
            return 0
    except (ValueError, RuntimeError, OSError, FileNotFoundError) as exc:
        parser.exit(2, f"SEO Fixer error: {exc}\n")
    print(json.dumps(m, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
