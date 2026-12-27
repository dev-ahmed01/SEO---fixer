"""Contextual fix triage, safe proposals only (no automatic production edits)."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

from seo_fixer.foundation.core import Issue

SEVERITY = {"high": 4, "medium": 3, "low": 2, "info": 1}
EFFORT = {
    "missing_title": "small", "missing_description": "small",
    "missing_h1": "small", "broken_internal_link": "small",
    "http_error": "investigate", "noindex": "investigate",
    "low_lab_performance": "investigate", "mobile_http_error": "investigate",
    "field_vital_needs_review": "investigate",
}


def prioritize_fixes(issues: list[Issue], graph: dict,
                     traffic: dict[str, float] | None = None) -> list[dict]:
    """Triage by severity, sampled graph importance and optional historical traffic.
    
    Scores are operational heuristics, not predicted ranking or uplift.
    """
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    traffic = traffic or {}
    top_flow = max((n["link_flow"] for n in nodes.values()), default=0) or 1
    max_traffic = max(traffic.values(), default=0) or 1
    result = []
    for issue in issues:
        flow = nodes.get(issue.url, {}).get("link_flow", 0) / top_flow
        visits = max(0, traffic.get(issue.url, 0)) / max_traffic
        priority = round(20 * SEVERITY.get(issue.severity, 1) + 15 * flow + 5 * visits, 1)
        result.append({
            "code": issue.code, "url": issue.url, "severity": issue.severity,
            "priority": priority, "effort": EFFORT.get(issue.code, "review"),
            "evidence": issue.evidence, "why": issue.message,
            "suggested_action": issue.recommendation,
            "approval_required": True, "state": "proposal_only",
            "note": "Prioritization proxy; not estimated traffic uplift. Never auto-edits websites.",
        })
    return sorted(result, key=lambda r: (-r["priority"], r["code"], r["url"]))


def export_proposals(recommendations: list[dict], destination: str | Path) -> None:
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "mode": "review_only_no_mutations",
        "recommendations": recommendations,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
