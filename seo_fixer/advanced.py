"""Additional technical exports and report-facing diagnostic conversion."""
from __future__ import annotations

import csv
from dataclasses import asdict
import json
from pathlib import Path

from .core import Issue
from .links import export_graph
from .performance import performance_issues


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
