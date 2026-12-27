"""Additional technical exports and report-facing diagnostic conversion."""
from __future__ import annotations

import csv
from dataclasses import asdict
import json
from pathlib import Path

from seo_fixer.foundation.core import Issue
from seo_fixer.analyze.links import export_graph
from seo_fixer.analyze.performance import performance_issues


def technical_issues(performance: list[dict], mobile: list[dict],
                     enabled: set[str] | None = None) -> list[Issue]:
    result = []
    messages = {
        "pagespeed_unavailable": "Check API access/quota or sample this page again.",
        "low_lab_performance": "Inspect Lighthouse opportunities and repeat on representative pages.",
        "field_vital_needs_review": "Review real-user LCP, INP and CLS and verify device segment.",
        "mobile_http_error": "Check mobile user-agent handling and avoid mobile-only errors.",
        "mobile_redirect_mismatch": "Ensure mobile users reach equivalent destination content.",
        "mobile_content_parity": "Compare meaningful main content on mobile and desktop.",
        "mobile_horizontal_overflow": "Fix elements extending outside the mobile viewport.",
        "small_touch_targets": "Increase small interactive target hit areas; inspect before editing.",
        "small_mobile_text": "Review mobile text legibility and font sizing.",
        "mobile_check_unavailable": "Review Playwright setup and browser/network permissions.",
        "unsupported_mobile_media": "Replace legacy Flash embeds with broadly supported HTML5 media.",
    }
    for raw in performance_issues(performance):
        if enabled is None or raw["code"] in enabled:
            result.append(Issue(raw["code"], raw["severity"], raw["url"],
                                raw["message"], messages[raw["code"]], raw["evidence"]))
    for item in mobile:
        for flag in item.get("flags", []):
            if enabled is not None and flag not in enabled:
                continue
            result.append(Issue(
                flag, "info" if flag == "mobile_check_unavailable" else "medium",
                item["url"], flag.replace("_", " ").capitalize(),
                messages[flag], f"mobile parity={item.get('parity_jaccard', 'n/a')}",
            ))
    return result


def save_technical(output: str | Path, graph: dict,
                   performance: list[dict], mobile: list[dict],
                   graph_limit: int = 800) -> None:
    dest = Path(output)
    dest.mkdir(parents=True, exist_ok=True)
    export_graph(graph, dest, max_nodes=graph_limit)
    (dest / "performance.json").write_text(
        json.dumps(performance, indent=2, ensure_ascii=False), encoding="utf-8")
    (dest / "mobile.json").write_text(
        json.dumps(mobile, indent=2, ensure_ascii=False), encoding="utf-8")
    def protect(value) -> str:
        s = str(value) if value is not None else ""
        return "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s
    pcols = ["url", "strategy", "lab_score", "lab_lcp_ms", "lab_cls", "lab_tbt_ms",
             "field_lcp_ms", "field_inp_ms", "field_cls", "field_data_source", "error",
             "opportunities"]
    mcols = ["url", "desktop_status", "mobile_status", "mobile_score", "parity_jaccard",
             "small_targets", "small_text", "unsupported_media", "scroll_width", "viewport_width",
             "flags", "error"]
    for name, rows, columns in (
        ("performance.csv", performance, pcols),
        ("mobile.csv", mobile, mcols),
    ):
        with (dest / name).open("w", newline="", encoding="utf-8-sig") as fp:
            writer = csv.DictWriter(fp, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                writer.writerow({
                    key: protect(json.dumps(row[key], ensure_ascii=False)
                                 if isinstance(row.get(key), (list, dict))
                                 else row.get(key, ""))
                    for key in columns
                })



def append_technical_summary(output: str | Path, graph: dict,
                             performance: list[dict], mobile: list[dict]) -> None:
    """Append technical observations to the human-readable report after base export."""
    from statistics import mean
    dest = Path(output) / "report.md"
    if not dest.is_file():
        return
    lines = ["", "## Link architecture", "",
             f"- Observed pages: {len(graph.get('nodes', []))}",
             f"- Observed internal edges: {len(graph.get('edges', []))}",
             f"- Pages with no sampled inbound links: {sum(bool(n.get('unlinked_in_sample')) for n in graph.get('nodes', []))}",
             "- This is only a sampled crawl graph; link_flow is not Google's PageRank.",
             "", "## PageSpeed Insights samples", ""]
    good = [x for x in performance if isinstance(x.get("lab_score"), (int, float))]
    if good:
        lines.append(f"- Successful Lighthouse lab samples: {len(good)}")
        lines.append(f"- Mean sampled Lighthouse performance: {round(mean(x['lab_score'] for x in good))}/100")
        for row in good[:10]:
            lines.append(
                f"- {row['url']} ({row['strategy']}): lab score {row['lab_score']}/100, "
                f"lab LCP {row.get('lab_lcp_ms', 'n/a')} ms, field INP {row.get('field_inp_ms', 'n/a')} ms"
            )
        lines.append("- Field data may be URL-level, origin-level or unavailable; see performance.csv.")
    else:
        lines.append("- No successful PSI samples in this audit.")
    lines += ["", "## Mobile/desktop sample checks", ""]
    available = [x for x in mobile if isinstance(x.get("mobile_score"), (int, float))]
    if available:
        lines.append(f"- Browser comparison samples: {len(available)}")
        lines.append(f"- Mean heuristic mobile score: {round(mean(x['mobile_score'] for x in available))}/100")
        for row in available[:10]:
            lines.append(
                f"- {row['url']}: heuristic {row['mobile_score']}/100; "
                f"flags: {', '.join(row.get('flags', [])) or 'none'}"
            )
        lines.append("- These are heuristic indicators, not Google's retired Mobile-Friendly Test.")
    else:
        lines.append("- No successful mobile/desktop browser comparisons.")
    with dest.open("a", encoding="utf-8") as fp:
        fp.write("\n" + "\n".join(lines) + "\n")
