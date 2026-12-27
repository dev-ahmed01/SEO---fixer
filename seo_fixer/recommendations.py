"""Contextual fix triage, safe proposals only (no automatic production edits)."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

from .core import Issue
from .detector_registry import effort_for, impact_for

SEVERITY = {"high": 4, "medium": 3, "low": 2, "info": 1}
# Effort/impact estimates are centralized in detector_registry so the report,
# the fix proposals and the detector catalog all agree.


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
            "priority": priority,
            "effort": effort_for(issue.code, issue.severity),
            "impact": impact_for(issue.code, issue.severity),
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
