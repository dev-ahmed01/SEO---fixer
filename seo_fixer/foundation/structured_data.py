"""Conservative JSON-LD extraction and syntax diagnostics.

This is NOT the Google Rich Results Test. Absence of schema markup is not
automatically an SEO defect, and valid JSON-LD does not imply eligibility.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any

from bs4 import BeautifulSoup

from seo_fixer.foundation.core import Issue

MAX_SCRIPTS = 30
MAX_SCRIPT_BYTES = 150_000
MAX_ITEMS = 100
MAX_NESTING = 12

MESSAGES = {
    "jsonld_malformed": ("medium", "Fix JSON syntax in this JSON-LD script."),
    "jsonld_oversized": ("info", "Inspect unusually large structured data and validate it separately."),
    "jsonld_invalid_root": ("medium", "Use a JSON object or array of objects as a JSON-LD root."),
    "jsonld_missing_context": ("low", "Review whether this top-level JSON-LD document declares the intended @context."),
    "jsonld_missing_type": ("low", "Review whether the structured-data item requires an explicit @type."),
    "jsonld_unrecognized_context": ("info", "Review whether this context is intentional and recognized by its consumers."),
}

def _types(item: dict) -> list[str]:
    value = item.get("@type", [])
    if isinstance(value, str):
        return [value[:100]] if value else []
    if isinstance(value, list):
        return [x[:100] for x in value[:10] if isinstance(x, str) and x]
    return []

def _schema_context(value: Any) -> bool:
    if isinstance(value, str):
        return value.lower().rstrip("/") in {"https://schema.org", "http://schema.org"}
    if isinstance(value, list):
        return any(_schema_context(x) for x in value)
    if isinstance(value, dict):
        return _schema_context(value.get("@vocab")) or _schema_context(value.get("schema"))
    return False

def extract_jsonld(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    scripts = [s for s in soup.find_all("script")
               if "application/ld+json" in (s.get("type") or "").lower()]
    diagnostics = []
    items = []
    type_counts = Counter()
    for index, script in enumerate(scripts[:MAX_SCRIPTS], 1):
        raw = script.string if script.string is not None else script.get_text()
        raw = (raw or "").strip()
        if len(raw.encode("utf-8")) > MAX_SCRIPT_BYTES:
            diagnostics.append({"code": "jsonld_oversized", "block": index,
                                "evidence": "JSON-LD script exceeds the 150 KB safety limit"})
            continue
        try:
            root = json.loads(raw)
        except (ValueError, RecursionError):
            diagnostics.append({"code": "jsonld_malformed", "block": index,
                                "evidence": "JSON-LD could not be parsed"})
            continue
        roots = root if isinstance(root, list) else [root]
        if not roots or any(not isinstance(x, dict) for x in roots):
            diagnostics.append({"code": "jsonld_invalid_root", "block": index,
                                "evidence": "Top-level value must contain JSON objects"})
            continue
        for obj in roots:
            context = obj.get("@context")
            if context is None:
                diagnostics.append({"code": "jsonld_missing_context", "block": index,
                                    "evidence": "No top-level @context"})
            elif not _schema_context(context):
                diagnostics.append({"code": "jsonld_unrecognized_context", "block": index,
                                    "evidence": "Context is not a plain schema.org URL"})
            stack = [(obj, 0)]
            while stack and len(items) < MAX_ITEMS:
                node, depth = stack.pop()
                if not isinstance(node, dict):
                    continue
                if depth > MAX_NESTING:
                    diagnostics.append({"code": "jsonld_oversized", "block": index,
                                        "evidence": "Graph traversal depth limit exceeded"})
                    break
                if "@graph" in node:
                    graph = node.get("@graph")
                    if isinstance(graph, list):
                        stack.extend((v, depth + 1) for v in reversed(graph) if isinstance(v, dict))
                    elif isinstance(graph, dict):
                        stack.append((graph, depth + 1))
                types = _types(node)
                # @id-only references are legitimate and do not need @type.
                significant = any(k not in ("@id", "@context", "@graph") for k in node)
                if not types and significant:
                    diagnostics.append({"code": "jsonld_missing_type", "block": index,
                                        "evidence": "A described graph item has no @type"})
                if types:
                    for value in types:
                        type_counts[value] += 1
                    items.append({"types": types, "id_present": bool(node.get("@id")),
                                  "block": index})
    if len(scripts) > MAX_SCRIPTS:
        diagnostics.append({"code": "jsonld_oversized", "block": MAX_SCRIPTS + 1,
                            "evidence": "More than 30 JSON-LD scripts on one page"})
    return {
        "scripts": len(scripts),
        "items": items,
        "types": dict(sorted(type_counts.items())),
        "diagnostics": diagnostics[:120],
        "note": "Syntax-oriented heuristics only; validate eligibility in Google's Rich Results Test.",
    }

def structured_data_issues(audit, enabled: set[str] | None = None) -> list[Issue]:
    output = []
    for page in audit.pages:
        for finding in page.structured_data.get("diagnostics", []):
            code = finding["code"]
            if enabled is not None and code not in enabled:
                continue
            severity, recommendation = MESSAGES[code]
            output.append(Issue(
                code=code, severity=severity, url=page.url,
                message=f"JSON-LD block {finding['block']}: {finding['evidence']}.",
                recommendation=recommendation, evidence=f"script #{finding['block']}",
            ))
    return output
