"""Modular detector interface: a catalog of detector specs, configurable
thresholds, and a registration point for custom detectors.

This module is deliberately a leaf: it imports only from ``.core`` so that
``detectors``, ``links`` and ``report`` can all depend on it without cycles.
It does not re-implement the built-in detection logic that lives in
``detectors.detect`` and ``links.graph_issues``; instead it gives every issue
code a stable, enriched specification (human description, search-impact and
remediation-effort estimates, and the page types a detector applies to) and
lets integrators add their own detectors at runtime.

Nothing here changes a default audit's output. Configurable thresholds default
to the values the engine has always used, and the one new opt-in heuristic
(``slow_response``) stays dormant until a threshold is supplied.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace

from .core import Audit, Issue

# Severity ordering used across the project; re-exported for convenience.
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}
IMPACT_LEVELS = ("low", "medium", "high")
EFFORT_LEVELS = ("small", "medium", "investigate", "review")

# A detector may apply only to some kinds of page. "all" means every HTML page.
# These are advisory groupings for reporting and filtering, not a taxonomy the
# crawler enforces.
PAGE_TYPE_ALL = "all"


@dataclass(frozen=True)
class DetectorSpec:
    """The stable, user-facing description of a single detector.

    ``code`` is the identifier emitted on every :class:`~seo_fixer.core.Issue`.
    ``impact`` estimates the typical effect on search performance and ``effort``
    the work to resolve a finding; both are coarse, honest heuristics rather
    than predictions. ``page_types`` lists the page kinds the detector is
    meant for (``("all",)`` by default). ``source`` is ``"builtin"`` for
    engine detectors and ``"custom"`` for ones registered at runtime.
    """

    code: str
    severity: str
    description: str
    recommendation: str
    impact: str = "medium"
    effort: str = "review"
    page_types: tuple[str, ...] = (PAGE_TYPE_ALL,)
    enabled_by_default: bool = True
    source: str = "builtin"

    def applies_to(self, page_type: str) -> bool:
        return PAGE_TYPE_ALL in self.page_types or page_type in self.page_types

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "description": self.description,
            "recommendation": self.recommendation,
            "impact": self.impact,
            "effort": self.effort,
            "page_types": list(self.page_types),
            "enabled_by_default": self.enabled_by_default,
            "source": self.source,
        }


@dataclass
class DetectorConfig:
    """Runtime configuration for threshold-driven detectors.

    Defaults reproduce the engine's historical behavior exactly. ``slow_response_ms``
    is opt-in: left at ``0`` the ``slow_response`` detector never fires, so a
    default audit is unchanged.
    """

    title_min_length: int = 30
    title_max_length: int = 60
    description_min_length: int = 70
    description_max_length: int = 160
    thin_content_min_words: int = 150
    # Opt-in: milliseconds above which a page is flagged as slow. 0 disables it.
    slow_response_ms: int = 0

    def __post_init__(self) -> None:
        checks = {
            "title_min_length": self.title_min_length,
            "title_max_length": self.title_max_length,
            "description_min_length": self.description_min_length,
            "description_max_length": self.description_max_length,
            "thin_content_min_words": self.thin_content_min_words,
            "slow_response_ms": self.slow_response_ms,
        }
        for name, value in checks.items():
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.title_min_length > self.title_max_length:
            raise ValueError("title_min_length cannot exceed title_max_length")
        if self.description_min_length > self.description_max_length:
            raise ValueError("description_min_length cannot exceed description_max_length")

    def as_dict(self) -> dict:
        return {
            "title_min_length": self.title_min_length,
            "title_max_length": self.title_max_length,
            "description_min_length": self.description_min_length,
            "description_max_length": self.description_max_length,
            "thin_content_min_words": self.thin_content_min_words,
            "slow_response_ms": self.slow_response_ms,
        }


# --- Enrichment metadata for built-in codes --------------------------------
# Only impact/effort/description/page_types live here; severity and the
# remediation text remain owned by detectors.RULES (the single source of truth).
# Any code without an explicit entry resolves through the severity-derived
# fallbacks below, so the catalog is always complete.

_SEVERITY_IMPACT = {"high": "high", "medium": "medium", "low": "low", "info": "low"}
_SEVERITY_EFFORT = {"high": "investigate", "medium": "review", "low": "review", "info": "review"}

# code -> (impact, effort, page_types, description)
_METADATA: dict[str, tuple[str, str, tuple[str, ...], str]] = {
    "fetch_failed": ("high", "investigate", ("all",), "The URL could not be fetched at all."),
    "http_error": ("high", "investigate", ("all",), "The page returned a 4xx/5xx HTTP status."),
    "unexpected_status": ("medium", "review", ("all",), "The page returned a non-200 success/redirect status."),
    "redirected": ("low", "small", ("all",), "An internal URL resolved through one or more redirects."),
    "robots_blocked": ("low", "review", ("all",), "robots.txt disallowed crawling this URL."),
    "missing_title": ("high", "small", ("all",), "The page has no HTML <title>."),
    "short_title": ("low", "small", ("all",), "The title is shorter than the configured minimum."),
    "long_title": ("low", "small", ("all",), "The title is longer than the configured maximum."),
    "duplicate_title": ("medium", "review", ("all",), "Several crawled pages share the same title."),
    "missing_description": ("medium", "small", ("all",), "The page has no meta description."),
    "short_description": ("low", "small", ("all",), "The meta description is shorter than configured."),
    "long_description": ("low", "small", ("all",), "The meta description is longer than configured."),
    "duplicate_description": ("low", "review", ("all",), "Several crawled pages share the same meta description."),
    "missing_h1": ("medium", "small", ("all",), "The page has no H1 heading."),
    "multiple_h1": ("low", "small", ("all",), "The page has more than one H1 heading."),
    "heading_level_jump": ("low", "small", ("article",), "Heading levels skip a level in sequence."),
    "sparse_subheadings": ("low", "review", ("article",), "A long page has no H2 subheadings."),
    "missing_canonical": ("medium", "small", ("all",), "No rel=canonical link is present."),
    "multiple_canonicals": ("high", "small", ("all",), "More than one canonical link is declared."),
    "external_canonical": ("medium", "investigate", ("all",), "The canonical points to another domain."),
    "nonself_canonical": ("low", "review", ("all",), "The canonical differs from the fetched URL."),
    "noindex": ("medium", "investigate", ("all",), "The page declares a noindex directive."),
    "noindex_inlinked": ("medium", "investigate", ("all",), "A noindex page still receives internal links (wasted link flow)."),
    "nofollow": ("low", "investigate", ("all",), "The page declares a page-wide nofollow directive."),
    "missing_html_lang": ("low", "small", ("all",), "The <html> element has no lang attribute."),
    "missing_viewport": ("medium", "small", ("all",), "No responsive viewport meta tag is present."),
    "thin_content": ("low", "review", ("all",), "The page has fewer words than the configured minimum."),
    "images_missing_alt": ("medium", "small", ("all",), "Informative images are missing alt text."),
    "empty_anchor": ("low", "small", ("all",), "Links have no discernible text or accessible name."),
    "mixed_content": ("medium", "small", ("all",), "An HTTPS page references resources over HTTP."),
    "hreflang_missing_href": ("medium", "small", ("all",), "An hreflang alternate is missing its href."),
    "broken_internal_link": ("high", "small", ("all",), "An internal link targets a failing URL."),
    "broken_external_link": ("medium", "small", ("all",), "An external link targets a confirmed 404/410."),
    "slow_response": ("medium", "investigate", ("all",), "Server response time exceeds the configured threshold."),
    "render_failed": ("low", "investigate", ("all",), "Browser rendering failed; only server HTML was analyzed."),
    "low_content_score": ("low", "review", ("article",), "A heuristic content-quality score is low."),
    "long_paragraphs": ("low", "review", ("article",), "Several paragraphs are very long."),
    "low_text_html_ratio": ("low", "review", ("all",), "Visible text is a small fraction of the HTML."),
    "repeated_boilerplate": ("low", "review", ("all",), "Most paragraphs recur across crawled pages."),
    "identical_body": ("medium", "review", ("all",), "Another crawled URL has identical body text."),
    "keyword_missing_title": ("low", "small", ("all",), "An assigned keyword is absent from the title."),
    "keyword_missing_h1": ("low", "small", ("all",), "An assigned keyword is absent from the H1."),
    "keyword_absent_body": ("medium", "review", ("all",), "An assigned keyword is absent from the body."),
    "keyword_stuffing": ("medium", "review", ("all",), "An assigned keyword repeats unnaturally often."),
    "target_keyword_overlap": ("low", "review", ("all",), "Multiple pages target the same assigned keyword."),
    "competitor_topic_gap": ("low", "review", ("article",), "Competitor pages often use terms missing here."),
    "unlinked_in_sample": ("low", "review", ("all",), "No inbound internal links within the crawl sample."),
    "deep_redirect_chain": ("medium", "small", ("all",), "A URL resolves through three or more redirect hops."),
    "pagination_depth": ("low", "review", ("all",), "A pagination-like URL has no crawled outgoing links."),
    "excessive_pagination": ("low", "review", ("all",), "The crawl sample contains many pagination-like URLs."),
    "jsonld_malformed": ("medium", "small", ("product", "article"), "A JSON-LD block has invalid syntax."),
    "jsonld_oversized": ("low", "review", ("all",), "A JSON-LD block is unusually large."),
    "jsonld_invalid_root": ("medium", "small", ("product", "article"), "JSON-LD root is not an object or array of objects."),
    "jsonld_missing_context": ("low", "small", ("all",), "A standalone JSON-LD item has no @context."),
    "jsonld_missing_type": ("low", "small", ("all",), "A JSON-LD item has no @type."),
    "jsonld_unrecognized_context": ("low", "review", ("all",), "A JSON-LD @context is not schema.org."),
    "unsupported_mobile_media": ("low", "review", ("all",), "Legacy/unsupported media embeds were found."),
    "pagespeed_unavailable": ("low", "review", ("all",), "PageSpeed Insights data could not be retrieved."),
    "low_lab_performance": ("medium", "investigate", ("all",), "Lab performance score is low."),
    "field_vital_needs_review": ("medium", "investigate", ("all",), "Field Core Web Vitals need review."),
    "mobile_http_error": ("high", "investigate", ("all",), "The page errors for a mobile user agent."),
    "mobile_redirect_mismatch": ("medium", "investigate", ("all",), "Mobile users are redirected to unrelated content."),
    "mobile_content_parity": ("medium", "review", ("all",), "Mobile and desktop main content differ materially."),
    "mobile_horizontal_overflow": ("medium", "review", ("all",), "Layout overflows the mobile viewport."),
    "small_touch_targets": ("low", "review", ("all",), "Interactive targets may be too small on mobile."),
    "small_mobile_text": ("low", "review", ("all",), "Text may be too small at mobile widths."),
    "mobile_check_unavailable": ("low", "review", ("all",), "The browser-based mobile check could not run."),
    "page_metric_outlier": ("low", "review", ("all",), "A page's metrics are statistical outliers."),
    "historical_regression": ("medium", "investigate", ("all",), "A metric regressed versus a previous crawl."),
}


def impact_for(code: str, severity: str = "medium") -> str:
    entry = _METADATA.get(code)
    if entry:
        return entry[0]
    spec = _CUSTOM.get(code)
    if spec:
        return spec[0].impact
    return _SEVERITY_IMPACT.get(severity, "medium")


def effort_for(code: str, severity: str = "medium") -> str:
    entry = _METADATA.get(code)
    if entry:
        return entry[1]
    spec = _CUSTOM.get(code)
    if spec:
        return spec[0].effort
    return _SEVERITY_EFFORT.get(severity, "review")


def page_types_for(code: str) -> tuple[str, ...]:
    entry = _METADATA.get(code)
    if entry:
        return entry[2]
    spec = _CUSTOM.get(code)
    if spec:
        return spec[0].page_types
    return (PAGE_TYPE_ALL,)


def describe(code: str) -> str:
    entry = _METADATA.get(code)
    if entry:
        return entry[3]
    spec = _CUSTOM.get(code)
    if spec:
        return spec[0].description
    return code.replace("_", " ").capitalize()


# --- Custom detector registration ------------------------------------------
# A custom detector is a spec plus a callable that, given the audit and the
# active config, returns an iterable of fully-formed Issue objects. Codes are
# namespaced by convention (e.g. "custom:my_rule") but any non-colliding code
# is accepted.

CustomDetector = Callable[[Audit, DetectorConfig], Iterable[Issue]]
_CUSTOM: dict[str, tuple[DetectorSpec, CustomDetector]] = {}


def register_detector(spec: DetectorSpec, detector: CustomDetector) -> None:
    """Register a custom detector. Raises on invalid specs or code collisions
    with built-in detectors (use ``override=`` semantics by unregistering first)."""
    if spec.severity not in SEVERITY_ORDER:
        raise ValueError(f"Invalid severity '{spec.severity}'; expected one of {sorted(SEVERITY_ORDER)}")
    if spec.impact not in IMPACT_LEVELS:
        raise ValueError(f"Invalid impact '{spec.impact}'; expected one of {IMPACT_LEVELS}")
    if not callable(detector):
        raise ValueError("detector must be callable")
    if spec.code in _METADATA:
        raise ValueError(f"'{spec.code}' collides with a built-in detector code")
    if not spec.page_types:
        raise ValueError("page_types cannot be empty")
    _CUSTOM[spec.code] = (replace(spec, source="custom"), detector)


def unregister_detector(code: str) -> None:
    _CUSTOM.pop(code, None)


def clear_custom_detectors() -> None:
    """Remove every registered custom detector (useful in tests)."""
    _CUSTOM.clear()


def custom_detectors() -> list[tuple[DetectorSpec, CustomDetector]]:
    return list(_CUSTOM.values())


def custom_codes() -> set[str]:
    return set(_CUSTOM)


def custom_specs() -> list[DetectorSpec]:
    return [spec for spec, _ in _CUSTOM.values()]


def spec_for(code: str, rules: dict[str, tuple[str, str]]) -> DetectorSpec:
    """Build the enriched spec for a single code from a ``RULES``-style dict."""
    if code in _CUSTOM:
        return _CUSTOM[code][0]
    severity, recommendation = rules[code]
    return DetectorSpec(
        code=code,
        severity=severity,
        recommendation=recommendation,
        description=describe(code),
        impact=impact_for(code, severity),
        effort=effort_for(code, severity),
        page_types=page_types_for(code),
    )


def build_catalog(rules: dict[str, tuple[str, str]]) -> list[DetectorSpec]:
    """Return every known detector spec: built-ins from ``rules`` plus any
    registered custom detectors, sorted by severity then code."""
    specs = [spec_for(code, rules) for code in rules]
    specs.extend(custom_specs())
    return sorted(specs, key=lambda s: (SEVERITY_ORDER.get(s.severity, 9), s.code))


def known_codes(rules: dict[str, tuple[str, str]]) -> set[str]:
    """Every code a caller may legitimately enable: built-ins plus customs."""
    return set(rules) | custom_codes()
