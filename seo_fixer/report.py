"""Portable audit exports: JSON, CSV, human-readable Markdown."""
from __future__ import annotations

from collections import Counter
import csv
from dataclasses import asdict
import json
from pathlib import Path

from .core import Audit, Issue
from .detector_registry import effort_for, impact_for


def export(audit: Audit, issues: list[Issue], output: str | Path,
           settings: dict | None = None, comparisons: list[dict] | None = None) -> dict:
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=True)

    def csv_safe(value: object) -> str:
        raw = str(value)
        # Protect spreadsheet users from formula injection in untrusted site text.
        return "'" + raw if raw.lstrip().startswith(("=", "+", "-", "@")) else raw

    counts = Counter(i.code for i in issues)
    severities = Counter(i.severity for i in issues)
    impacts = Counter(impact_for(i.code, i.severity) for i in issues)
    # Executive-summary ranking: categories by prevalence, with search impact.
    top_categories = [
        {
            "code": code,
            "count": count,
            "severity": next(i.severity for i in issues if i.code == code),
            "impact": impact_for(code, next(i.severity for i in issues if i.code == code)),
            "effort": effort_for(code, next(i.severity for i in issues if i.code == code)),
        }
        for code, count in counts.most_common(10)
    ]
    summary = {
        "start_url": audit.start_url,
        "total_pages": len(audit.pages),
        "pages_fetched": sum(bool(p.status) for p in audit.pages),
        "blocked_by_robots": sum(p.error == "blocked_by_robots" for p in audit.pages),
        "total_issues": len(issues),
        "content_pages": sum(bool(p.content) for p in audit.pages),
        "competitor_comparisons": comparisons or [],
        "issues_by_type": dict(sorted(counts.items())),
        "issues_by_severity": dict(sorted(severities.items())),
        "issues_by_impact": dict(sorted(impacts.items())),
        "top_issue_categories": top_categories,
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
                col: csv_safe(" | ".join(str(x) for x in values[col])
                              if isinstance(values[col], list) else values[col])
                for col in page_columns
            })
    with (directory / "issues.csv").open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(
            fp, fieldnames=["code", "severity", "impact", "effort", "url",
                            "message", "recommendation", "evidence"]
        )
        writer.writeheader()
        for issue in issues:
            row = asdict(issue)
            row["impact"] = impact_for(issue.code, issue.severity)
            row["effort"] = effort_for(issue.code, issue.severity)
            writer.writerow({key: csv_safe(row[key]) for key in writer.fieldnames})


    with (directory / "content.csv").open("w", newline="", encoding="utf-8-sig") as fp:
        columns = [
            "url", "quality_score", "word_count", "sentence_count",
            "average_sentence_words", "lexical_diversity_sample",
            "named_entities", "named_entity_token_ratio", "text_html_ratio",
            "boilerplate_ratio", "uniqueness_proxy", "heading_counts",
            "elements", "keywords", "suggestions", "score_details",
            "experimental_model_probabilities",
        ]
        writer = csv.DictWriter(fp, fieldnames=columns)
        writer.writeheader()
        for page in audit.pages:
            if not page.content:
                continue
            c = page.content
            writer.writerow({
                key: csv_safe(page.url if key == "url" else
                              json.dumps(c.get(key), ensure_ascii=False) if
                              isinstance(c.get(key), (dict, list)) else c.get(key, ""))
                for key in columns
            })
    with (directory / "competitor_gaps.csv").open("w", newline="", encoding="utf-8-sig") as fp:
        columns = [
            "keyword", "page_url", "sample_size", "median_competitor_words",
            "median_competitor_h2", "potential_topic_gaps", "competitor_urls", "note",
        ]
        writer = csv.DictWriter(fp, fieldnames=columns)
        writer.writeheader()
        for gap in comparisons or []:
            writer.writerow({
                "keyword": csv_safe(gap["keyword"]),
                "page_url": csv_safe(gap["page_url"]),
                "sample_size": gap["sample_size"],
                "median_competitor_words": gap["median_competitor_words"],
                "median_competitor_h2": gap["median_competitor_h2"],
                "potential_topic_gaps": csv_safe(", ".join(gap["potential_topic_gaps"])),
                "competitor_urls": csv_safe(", ".join(c["url"] for c in gap["competitors"])),
                "note": csv_safe(gap["note"]),
            })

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
    if top_categories:
        lines += ["", "## Top issue categories", "",
                  "| Category | Count | Severity | Search impact | Effort |",
                  "| --- | ---: | --- | --- | --- |"]
        for cat in top_categories:
            lines.append(
                f"| {cat['code']} | {cat['count']} | {cat['severity']} "
                f"| {cat['impact']} | {cat['effort']} |")
    lines += ["", "## Findings by type", ""]
    for code, count in counts.most_common():
        lines += [f"### {code} ({count})", ""]
        examples = [i for i in issues if i.code == code]
        sev = examples[0].severity
        lines += [
            f"Severity: {sev}. Search impact: {impact_for(code, sev)}. "
            f"Effort to resolve: {effort_for(code, sev)}.", "",
            f"Recommended action: {examples[0].recommendation}", ""]
        for i in examples[:20]:
            lines.append(f"- {i.url} — {i.message}" + (f" ({i.evidence})" if i.evidence else ""))
        if len(examples) > 20:
            lines.append(f"- ...and {len(examples) - 20} further URLs (see issues.csv)")
        lines.append("")
    lines += ["## Content quality overview", ""]
    measured = [p for p in audit.pages if p.content]
    if measured:
        average = round(sum(p.content["quality_score"] for p in measured) / len(measured))
        lines += [f"- Analyzed content pages: {len(measured)}",
                  f"- Average heuristic score: {average}/100", ""]
        for p in sorted(measured, key=lambda x: x.content["quality_score"])[:10]:
            c = p.content
            lines.append(f"- {p.url}: {c['quality_score']}/100, {c['word_count']} words; " +
                         ("; ".join(c["suggestions"][:2]) or "No specific suggestions"))
    else:
        lines.append("No HTML pages were eligible for content analysis.")
    lines += ["", "## Competitor comparisons", ""]
    if not comparisons:
        lines.append("No competitor sample was provided.")
    for comp in comparisons or []:
        lines += [
            f"### {comp['keyword']} — {comp['page_url']}", "",
            f"- Accessible reference pages: {comp['sample_size']}",
            f"- Median reference word count: {comp['median_competitor_words']}",
            f"- Median reference H2 count: {comp['median_competitor_h2']}",
            f"- Candidate topic terms: {', '.join(comp['potential_topic_gaps']) or 'none'}",
            f"- {comp['note']}", "",
        ]
    lines += ["", "## Interpretation", "",
              "Character and word-count thresholds are heuristic prompts for manual review, not Google ranking rules.",
              "Robots-blocked pages are not fetched or evaluated for on-page issues.",
              "Links that were not fetched are not assumed to be broken.",
              "Content scores are transparent heuristics, not trained rankings or Google's scoring.",
              "Competitor result ranks come from the supplied provider or CSV and are not independently verified.", ""]
    (directory / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return summary
