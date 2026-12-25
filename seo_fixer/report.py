"""Portable audit exports: JSON, CSV, human-readable Markdown."""
from __future__ import annotations

from collections import Counter
import csv
from dataclasses import asdict
import json
from pathlib import Path

from .core import Audit, Issue


def export(audit: Audit, issues: list[Issue], output: str | Path, settings: dict | None = None) -> dict:
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=True)
    counts = Counter(i.code for i in issues)
    severities = Counter(i.severity for i in issues)
    summary = {
        "start_url": audit.start_url,
        "total_pages": len(audit.pages),
        "pages_fetched": sum(bool(p.status) for p in audit.pages),
        "blocked_by_robots": sum(p.error == "blocked_by_robots" for p in audit.pages),
        "total_issues": len(issues),
        "issues_by_type": dict(sorted(counts.items())),
        "issues_by_severity": dict(sorted(severities.items())),
        "settings": settings or {},
        "pages": [asdict(p) for p in audit.pages],
        "issues": [asdict(i) for i in issues],
    }
    (directory / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    page_columns = [
        "url", "final_url", "status", "content_type", "title", "description",
        "h1", "canonicals", "robots", "language", "viewport", "word_count",
        "images_count", "images_without_alt", "redirects", "elapsed_ms", "error",
    ]
    with (directory / "pages.csv").open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(fp, fieldnames=page_columns)
        writer.writeheader()
        for page in audit.pages:
            values = asdict(page)
            writer.writerow({
                col: " | ".join(str(x) for x in values[col]) if isinstance(values[col], list)
                else values[col] for col in page_columns
            })
    with (directory / "issues.csv").open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(
            fp, fieldnames=["code", "severity", "url", "message", "recommendation", "evidence"]
        )
        writer.writeheader()
        for issue in issues:
            writer.writerow(asdict(issue))

    lines = [
        "# SEO Fixer audit", "",
        f"Starting URL: {audit.start_url}", "",
        f"- Pages visited: {len(audit.pages)}",
        f"- Pages with HTTP responses: {summary['pages_fetched']}",
        f"- Robots-blocked URLs: {summary['blocked_by_robots']}",
        f"- Total findings: {len(issues)}", "",
        "## Findings by severity", ""
    ]
    for severity in ("high", "medium", "low", "info"):
        lines.append(f"- {severity.title()}: {severities[severity]}")
    lines += ["", "## Findings by type", ""]
    for code, count in counts.most_common():
        lines += [f"### {code} ({count})", ""]
        examples = [i for i in issues if i.code == code]
        lines += [f"Severity: {examples[0].severity}.", "",
                  f"Recommended action: {examples[0].recommendation}", ""]
        for i in examples[:20]:
            lines.append(f"- {i.url} — {i.message}" + (f" ({i.evidence})" if i.evidence else ""))
        if len(examples) > 20:
            lines.append(f"- ...and {len(examples) - 20} further URLs (see issues.csv)")
        lines.append("")
    lines += ["## Interpretation", "",
              "Character and word-count thresholds are heuristic prompts for manual review, not Google ranking rules.",
              "Robots-blocked pages are not fetched or evaluated for on-page issues.",
              "Links that were not fetched are not assumed to be broken.", ""]
    (directory / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return summary
