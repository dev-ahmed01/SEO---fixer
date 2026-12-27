"""Offline detector-accuracy evaluation harness.

This module scores the statically determinable technical-SEO detectors against a
labeled corpus of synthetic sites with hand-authored ground truth. It performs no
network I/O: pages are parsed from in-memory HTML (via :func:`extract_html`) or are
supplied as pre-built :class:`Page` objects (for status/redirect/error scenarios),
assembled into an :class:`Audit`, and run through the same detector functions the
crawl pipeline uses.

Scope and honesty
-----------------
Only detectors whose output is fully determined by crawled page content are scored
(:data:`EVALUABLE`). Detectors that require live PageSpeed/Lighthouse, a Playwright
browser, crawl history, external link checks, or competitor sampling are listed in
:data:`LIVE_ONLY` and are reported as *not evaluated* rather than silently assumed
correct.

Ground truth is authored from detector *intent* (documented thresholds and the
remediation guidance in :data:`seo_fixer.detectors.RULES`), not by observing current
output, so the precision/recall it reports is a real measurement of agreement
between intent and implementation, not a tautology. A per-page ``ignore`` set lets a
scenario decline to assert a verdict on fuzzy composite codes, so those cells count
as neither true nor false. The synthetic corpus is a controlled substitute for a
manually labeled crawl of real sites; it exercises detector logic deterministically
but cannot capture the full variety of the live web.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from seo_fixer.analyze.content import analyze_audit
from seo_fixer.foundation.core import Audit, Issue, Page, extract_html
from seo_fixer.detect.detectors import RULES, detect
from seo_fixer.analyze.links import graph_issues, link_graph
from seo_fixer.foundation.structured_data import structured_data_issues

# Detectors that cannot be exercised without live services or data this offline
# harness deliberately does not provide. They are reported, never scored.
LIVE_ONLY: frozenset[str] = frozenset({
    # PageSpeed Insights / Lighthouse lab + CrUX field data
    "low_lab_performance", "field_vital_needs_review", "pagespeed_unavailable",
    # Playwright two-viewport mobile checks
    "mobile_http_error", "mobile_redirect_mismatch", "mobile_content_parity",
    "mobile_horizontal_overflow", "small_touch_targets", "small_mobile_text",
    "mobile_check_unavailable", "unsupported_mobile_media",
    # Isolation Forest / historical regression (needs crawl history)
    "page_metric_outlier", "historical_regression",
    # Require external link checking / competitor sampling during a live crawl
    "broken_external_link", "competitor_topic_gap",
})

#: Every rule the offline harness can produce and therefore score.
EVALUABLE: frozenset[str] = frozenset(RULES) - LIVE_ONLY

# Composite/heuristic content codes whose exact firing is hard to assert by hand.
# Scenarios may opt in by listing them in ``expected`` or dropping them from
# ``ignore``; by default they are neither rewarded nor penalized on defect pages.
# Clean pages (``clean=True``) override this and assert the full evaluable set is
# empty, so they remain strong false-positive probes for these codes too.
DEFAULT_IGNORE: frozenset[str] = frozenset({
    "low_content_score", "repeated_boilerplate", "low_text_html_ratio",
})


@dataclass
class GroundTruthPage:
    """One labeled page in a corpus site.

    Exactly one of ``html`` or ``page`` describes the page body. ``expected`` is the
    set of evaluable detector codes that *should* fire for this URL; ``ignore`` names
    codes not scored here. For ``clean`` pages, ``expected`` must be empty and the
    whole evaluable set is asserted negative (no ignore), making them FP probes.
    """

    url: str
    html: str | None = None
    page: Page | None = None
    status: int = 200
    content_type: str = "text/html; charset=utf-8"
    headers: dict[str, str] | None = None
    redirects: int = 0
    error: str = ""
    render_error: str = ""
    keywords: list[str] = field(default_factory=list)
    expected: set[str] = field(default_factory=set)
    ignore: set[str] = field(default_factory=set)
    clean: bool = False

    def build(self) -> Page:
        if self.page is not None:
            return self.page
        if self.html is None:
            raise ValueError(f"Page {self.url} needs html or a prebuilt Page")
        headers = {"content-type": self.content_type, **(self.headers or {})}
        page = extract_html(
            self.url, self.html, status=self.status,
            headers=headers, redirects=self.redirects,
        )
        if self.error:
            page.error = self.error
        if self.render_error:
            page.render_error = self.render_error
        return page

    def scored_expected(self) -> set[str]:
        bad = self.expected - EVALUABLE
        if bad:
            raise ValueError(f"{self.url} expects non-evaluable codes: {sorted(bad)}")
        if self.clean and self.expected:
            raise ValueError(f"clean page {self.url} cannot also expect {sorted(self.expected)}")
        return set(self.expected)

    def scored_ignore(self) -> set[str]:
        if self.clean:
            return set()
        return (DEFAULT_IGNORE | self.ignore) - self.expected


@dataclass
class GroundTruthSite:
    """A labeled synthetic site: a start URL plus its labeled pages."""

    name: str
    industry: str
    start_url: str
    pages: list[GroundTruthPage]
    notes: str = ""

    def keyword_map(self) -> dict[str, list[str]]:
        return {p.url: list(p.keywords) for p in self.pages if p.keywords}

    def audit(self) -> Audit:
        audit = Audit(start_url=self.start_url, pages=[p.build() for p in self.pages])
        analyze_audit(audit, self.keyword_map())
        return audit


@dataclass
class CodeMetrics:
    code: str
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def support(self) -> int:
        return self.tp + self.fn

    @property
    def precision(self) -> float:
        denom = self.tp + self.fp
        return self.tp / denom if denom else 1.0

    @property
    def recall(self) -> float:
        denom = self.tp + self.fn
        return self.tp / denom if denom else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    def to_dict(self) -> dict:
        return {
            "code": self.code, "tp": self.tp, "fp": self.fp, "fn": self.fn,
            "support": self.support,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
        }


@dataclass
class EvaluationResult:
    per_code: dict[str, CodeMetrics]
    per_site: dict[str, dict[str, float]]
    false_positives: list[tuple[str, str]]  # (code, url)
    false_negatives: list[tuple[str, str]]
    sites: int
    pages: int
    uncovered: list[str]        # evaluable codes with no ground-truth support
    not_evaluated: list[str]    # LIVE_ONLY codes

    @property
    def totals(self) -> CodeMetrics:
        t = CodeMetrics(code="__micro__")
        for m in self.per_code.values():
            t.tp += m.tp
            t.fp += m.fp
            t.fn += m.fn
        return t

    def macro(self) -> dict[str, float]:
        active = [m for m in self.per_code.values() if (m.tp + m.fp + m.fn)]
        if not active:
            return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "codes": 0}
        return {
            "precision": round(sum(m.precision for m in active) / len(active), 4),
            "recall": round(sum(m.recall for m in active) / len(active), 4),
            "f1": round(sum(m.f1 for m in active) / len(active), 4),
            "codes": len(active),
        }

    def to_dict(self) -> dict:
        micro = self.totals
        return {
            "sites": self.sites,
            "pages": self.pages,
            "evaluable_codes": len(EVALUABLE),
            "micro": {
                "tp": micro.tp, "fp": micro.fp, "fn": micro.fn,
                "precision": round(micro.precision, 4),
                "recall": round(micro.recall, 4),
                "f1": round(micro.f1, 4),
            },
            "macro": self.macro(),
            "per_code": {c: m.to_dict() for c, m in sorted(self.per_code.items())},
            "false_positives": [list(x) for x in self.false_positives],
            "false_negatives": [list(x) for x in self.false_negatives],
            "uncovered_evaluable_codes": sorted(self.uncovered),
            "not_evaluated_live_only": sorted(self.not_evaluated),
            "disclaimer": (
                "Synthetic corpus with ground truth authored from detector intent; "
                "a controlled substitute for a manually labeled crawl of real sites, "
                "not a measurement on the live web."
            ),
        }

    def to_markdown(self) -> str:
        micro, macro = self.totals, self.macro()
        lines = [
            "# Detector accuracy evaluation",
            "",
            f"- Sites: **{self.sites}** · Pages: **{self.pages}**",
            f"- Evaluable detectors: **{len(EVALUABLE)}** "
            f"(live-only, not evaluated: {len(self.not_evaluated)})",
            "",
            "## Headline metrics",
            "",
            "| Aggregate | Precision | Recall | F1 | TP | FP | FN |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            f"| Micro | {micro.precision:.3f} | {micro.recall:.3f} | {micro.f1:.3f} "
            f"| {micro.tp} | {micro.fp} | {micro.fn} |",
            f"| Macro ({macro['codes']} active codes) | {macro['precision']:.3f} "
            f"| {macro['recall']:.3f} | {macro['f1']:.3f} | | | |",
            "",
            "## Per-detector",
            "",
            "| Detector | Support | Precision | Recall | F1 | FP | FN |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for code, m in sorted(self.per_code.items(), key=lambda kv: (kv[1].f1, kv[0])):
            if not (m.tp + m.fp + m.fn):
                continue
            lines.append(
                f"| `{code}` | {m.support} | {m.precision:.3f} | {m.recall:.3f} "
                f"| {m.f1:.3f} | {m.fp} | {m.fn} |"
            )
        if self.false_positives:
            lines += ["", "## False positives (detector fired, ground truth negative)", ""]
            for code, url in self.false_positives[:50]:
                lines.append(f"- `{code}` on {url}")
        if self.false_negatives:
            lines += ["", "## False negatives (ground truth positive, detector silent)", ""]
            for code, url in self.false_negatives[:50]:
                lines.append(f"- `{code}` on {url}")
        if self.uncovered:
            lines += ["", "## Evaluable detectors with no positive ground-truth example",
                      "_(still probed negatively by clean pages)_", ""]
            lines.append(", ".join(f"`{c}`" for c in sorted(self.uncovered)))
        lines += [
            "", "## Not evaluated (require live services or history)", "",
            ", ".join(f"`{c}`" for c in sorted(self.not_evaluated)),
            "",
            "> Synthetic corpus; ground truth authored from detector intent. A "
            "controlled substitute for a manually labeled crawl, not a live-web result.",
            "",
        ]
        return "\n".join(lines)


def predicted_pairs(audit: Audit) -> set[tuple[str, str]]:
    """Run every offline detector source and collapse to (code, url) presence."""
    graph = link_graph(audit)
    issues: list[Issue] = (
        detect(audit)
        + structured_data_issues(audit)
        + graph_issues(audit, graph)
    )
    return {(i.code, i.url) for i in issues if i.code in EVALUABLE}


def evaluate(sites: list[GroundTruthSite]) -> EvaluationResult:
    per_code: dict[str, CodeMetrics] = {c: CodeMetrics(code=c) for c in EVALUABLE}
    per_site: dict[str, dict[str, float]] = {}
    false_positives: list[tuple[str, str]] = []
    false_negatives: list[tuple[str, str]] = []
    covered: set[str] = set()
    total_pages = 0

    for site in sites:
        audit = site.audit()
        predicted = predicted_pairs(audit)
        site_metrics = CodeMetrics(code=site.name)
        for gp in site.pages:
            total_pages += 1
            url = gp.build().url
            expected = gp.scored_expected()
            ignore = gp.scored_ignore()
            covered |= expected
            fired = {code for code, u in predicted if u == url}
            for code in EVALUABLE:
                if code in ignore:
                    continue
                is_expected = code in expected
                did_fire = code in fired
                if is_expected and did_fire:
                    per_code[code].tp += 1
                    site_metrics.tp += 1
                elif is_expected and not did_fire:
                    per_code[code].fn += 1
                    site_metrics.fn += 1
                    false_negatives.append((code, url))
                elif not is_expected and did_fire:
                    per_code[code].fp += 1
                    site_metrics.fp += 1
                    false_positives.append((code, url))
        # Key by start_url, which is unique per site; site.name repeats across clones.
        per_site[site.start_url] = {
            "name": site.name,
            "pages": len(site.pages),
            "precision": round(site_metrics.precision, 4),
            "recall": round(site_metrics.recall, 4),
            "f1": round(site_metrics.f1, 4),
            "fp": site_metrics.fp,
            "fn": site_metrics.fn,
        }

    uncovered = sorted(EVALUABLE - covered)
    false_positives.sort()
    false_negatives.sort()
    return EvaluationResult(
        per_code=per_code,
        per_site=per_site,
        false_positives=false_positives,
        false_negatives=false_negatives,
        sites=len(sites),
        pages=total_pages,
        uncovered=uncovered,
        not_evaluated=sorted(LIVE_ONLY),
    )


def write_reports(result: EvaluationResult, output_dir) -> dict[str, Path]:
    """Write ``evaluation.json`` and ``evaluation.md`` into ``output_dir``."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "evaluation.json"
    md_path = out / "evaluation.md"
    json_path.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    md_path.write_text(result.to_markdown(), encoding="utf-8")
    return {"json": json_path, "markdown": md_path}


def regressions(current: dict, baseline: dict, tolerance: float = 0.0) -> list[str]:
    """Return human-readable regressions of ``current`` against a ``baseline`` dict.

    A regression is any drop beyond ``tolerance`` in micro or macro precision/recall/F1,
    any per-code F1 drop beyond ``tolerance`` for a code the baseline scored, or any
    newly introduced false-positive detector code. Both dicts come from
    :meth:`EvaluationResult.to_dict`.
    """
    problems: list[str] = []
    for level in ("micro", "macro"):
        for metric in ("precision", "recall", "f1"):
            base = baseline.get(level, {}).get(metric)
            cur = current.get(level, {}).get(metric)
            if base is None or cur is None:
                continue
            if cur < base - tolerance:
                problems.append(
                    f"{level} {metric} regressed: {base:.4f} -> {cur:.4f}")
    base_codes = baseline.get("per_code", {})
    cur_codes = current.get("per_code", {})
    for code, base_m in base_codes.items():
        cur_m = cur_codes.get(code)
        if cur_m is None:
            problems.append(f"detector `{code}` is no longer evaluated")
            continue
        if cur_m["f1"] < base_m["f1"] - tolerance:
            problems.append(
                f"detector `{code}` F1 regressed: {base_m['f1']:.4f} -> {cur_m['f1']:.4f}")
    base_fp = {tuple(x) for x in baseline.get("false_positives", [])}
    cur_fp = {tuple(x) for x in current.get("false_positives", [])}
    new_fp_codes = sorted({c for c, _ in cur_fp} - {c for c, _ in base_fp})
    for code in new_fp_codes:
        problems.append(f"new false-positive detector code: `{code}`")
    return problems
