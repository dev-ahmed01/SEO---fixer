"""Argparse command line entry point."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
from pathlib import Path

from .crawler import CrawlConfig, Crawler, USER_AGENT
from .detectors import RULES, detect
from .report import export


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seo-fixer", description="Technical SEO crawler and auditor")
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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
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
        config = CrawlConfig(
            start_url=args.url, max_pages=args.max_pages, max_depth=args.max_depth,
            concurrency=args.concurrency, delay=args.delay, timeout=args.timeout,
            user_agent=args.user_agent, render_js=args.render_js,
            check_external=args.check_external, external_limit=args.external_limit,
            allow_private=args.allow_private
        )
        audit = asyncio.run(Crawler(config).crawl())
        issues = detect(audit, requested)
        summary = export(audit, issues, args.output,
                         {k: v for k, v in asdict(config).items() if k != "start_url"})
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(2, f"SEO Fixer error: {exc}\n")
    print(f"Crawled {summary['total_pages']} URLs; {summary['total_issues']} findings.")
    print(f"Reports saved to {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
