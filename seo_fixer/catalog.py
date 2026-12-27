"""Canonical technical-SEO issue catalog.

A single, machine-readable registry of every technical-SEO issue the tool knows
about, organized into categories, classified **major** or **minor**, and indexed for
fast parser lookup. It is the source of truth the detectors implement against.

Each entry has a stable ``id`` and a ``status``:

- ``implemented`` — a live detector emits this code. Its id equals the detector code,
  and its severity and recommendation are taken from
  :data:`seo_fixer.detectors.RULES` so the catalog never drifts from the code.
- ``planned`` — a recognized technical-SEO issue the tool does **not** yet detect.
  It carries its own severity and recommendation and names no detector. These make
  the coverage gaps explicit and serve as the backlog for new detectors.

The **major / minor** class is derived deterministically from severity
(``high``/``medium`` → major, ``low``/``info`` → minor) and stored on every entry, so
a consumer can filter on it without re-deriving.

Lookup indexes (all keyed for O(1) access): :data:`BY_ID`, :data:`BY_CATEGORY`,
:data:`BY_IMPACT`, :data:`BY_STATUS`, :data:`BY_SEVERITY`. :func:`to_dict` emits the
whole catalog plus prebuilt indexes as JSON-ready data.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from types import MappingProxyType

from .detectors import RULES

MAJOR_SEVERITIES = frozenset({"high", "medium"})


def impact_of(severity: str) -> str:
    """Map a 4-level severity to the major/minor class."""
    return "major" if severity in MAJOR_SEVERITIES else "minor"


# --------------------------------------------------------------------------- #
# Categories
# --------------------------------------------------------------------------- #
CATEGORIES: dict[str, str] = {
    "crawlability_indexing": "Crawling, status codes, redirects, canonicalization and indexability",
    "metadata": "Title, meta description, headings, language and viewport tags",
    "content": "Content depth, duplication, structure, readability and keyword targeting",
    "structured_data": "JSON-LD / schema.org structured-data syntax and validity",
    "links": "Internal and external link integrity",
    "accessibility": "Accessible names and alternative text that also affect SEO",
    "security": "Transport security and mixed content",
    "internationalization": "hreflang and multi-regional/multilingual signals",
    "performance": "Core Web Vitals (field) and Lighthouse (lab) performance",
    "mobile": "Mobile rendering, parity and usability",
    "diagnostics": "Statistical anomaly and regression flags for human review",
}

# --------------------------------------------------------------------------- #
# Implemented issues: (id, title, category). Severity + recommendation come from
# detectors.RULES. Every key of RULES must appear here exactly once (enforced by
# tests), so this map is the catalog's categorization of the live detectors.
# --------------------------------------------------------------------------- #
_IMPLEMENTED: tuple[tuple[str, str, str], ...] = (
    # crawlability_indexing
    ("fetch_failed", "Page could not be fetched", "crawlability_indexing"),
    ("http_error", "HTTP error status (4xx/5xx)", "crawlability_indexing"),
    ("unexpected_status", "Unexpected non-200 status", "crawlability_indexing"),
    ("redirected", "Internal link resolves through a redirect", "crawlability_indexing"),
    ("robots_blocked", "URL disallowed by robots.txt", "crawlability_indexing"),
    ("noindex", "Noindex directive present", "crawlability_indexing"),
    ("nofollow", "Page-wide nofollow directive", "crawlability_indexing"),
    ("missing_canonical", "Missing canonical URL", "crawlability_indexing"),
    ("multiple_canonicals", "Conflicting multiple canonical tags", "crawlability_indexing"),
    ("external_canonical", "Canonical points to another domain", "crawlability_indexing"),
    ("nonself_canonical", "Canonical differs from the fetched URL", "crawlability_indexing"),
    ("deep_redirect_chain", "Deep redirect chain", "crawlability_indexing"),
    ("pagination_depth", "Pagination page with no onward links", "crawlability_indexing"),
    ("excessive_pagination", "Excessive pagination in the crawl sample", "crawlability_indexing"),
    ("unlinked_in_sample", "Page unlinked within the crawl sample", "crawlability_indexing"),
    ("render_failed", "Browser rendering failed", "crawlability_indexing"),
    # metadata
    ("missing_title", "Missing HTML title", "metadata"),
    ("short_title", "Title shorter than recommended", "metadata"),
    ("long_title", "Title longer than recommended", "metadata"),
    ("missing_description", "Missing meta description", "metadata"),
    ("short_description", "Meta description shorter than recommended", "metadata"),
    ("long_description", "Meta description longer than recommended", "metadata"),
    ("missing_h1", "Missing H1 heading", "metadata"),
    ("multiple_h1", "Multiple H1 headings", "metadata"),
    ("missing_html_lang", "Missing html lang attribute", "metadata"),
    ("missing_viewport", "Missing responsive viewport tag", "metadata"),
    ("duplicate_title", "Duplicate title across pages", "metadata"),
    ("duplicate_description", "Duplicate meta description across pages", "metadata"),
    # content
    ("thin_content", "Thin content", "content"),
    ("low_content_score", "Low heuristic content-quality score", "content"),
    ("long_paragraphs", "Overly long paragraphs", "content"),
    ("heading_level_jump", "Skipped heading level", "content"),
    ("sparse_subheadings", "Long page without subheadings", "content"),
    ("low_text_html_ratio", "Low text-to-HTML ratio", "content"),
    ("repeated_boilerplate", "Mostly repeated boilerplate text", "content"),
    ("identical_body", "Identical body text across pages", "content"),
    ("keyword_missing_title", "Target keyword absent from title", "content"),
    ("keyword_missing_h1", "Target keyword absent from H1", "content"),
    ("keyword_absent_body", "Target keyword absent from body", "content"),
    ("keyword_stuffing", "Unnatural keyword repetition", "content"),
    ("target_keyword_overlap", "Multiple pages target the same keyword", "content"),
    ("competitor_topic_gap", "Topic terms common in competitor sample", "content"),
    # structured_data
    ("jsonld_malformed", "Malformed JSON-LD", "structured_data"),
    ("jsonld_oversized", "Oversized JSON-LD block", "structured_data"),
    ("jsonld_invalid_root", "Invalid JSON-LD root value", "structured_data"),
    ("jsonld_missing_context", "JSON-LD missing @context", "structured_data"),
    ("jsonld_missing_type", "JSON-LD item missing @type", "structured_data"),
    ("jsonld_unrecognized_context", "Non-schema.org JSON-LD context", "structured_data"),
    # links
    ("broken_internal_link", "Broken internal link", "links"),
    ("broken_external_link", "Broken external link", "links"),
    # accessibility
    ("images_missing_alt", "Images without alt text", "accessibility"),
    ("empty_anchor", "Link without an accessible name", "accessibility"),
    # security
    ("mixed_content", "Mixed (HTTP) content on an HTTPS page", "security"),
    # internationalization
    ("hreflang_missing_href", "hreflang alternate without href", "internationalization"),
    # performance
    ("pagespeed_unavailable", "PageSpeed data unavailable", "performance"),
    ("low_lab_performance", "Low Lighthouse lab performance", "performance"),
    ("field_vital_needs_review", "Core Web Vitals field metric needs review", "performance"),
    # mobile
    ("mobile_http_error", "Mobile user-agent HTTP error", "mobile"),
    ("mobile_redirect_mismatch", "Mobile-only redirect mismatch", "mobile"),
    ("mobile_content_parity", "Mobile/desktop content parity gap", "mobile"),
    ("mobile_horizontal_overflow", "Mobile horizontal overflow", "mobile"),
    ("small_touch_targets", "Touch targets too small", "mobile"),
    ("small_mobile_text", "Mobile text too small", "mobile"),
    ("mobile_check_unavailable", "Mobile check unavailable", "mobile"),
    ("unsupported_mobile_media", "Unsupported mobile media embed", "mobile"),
    # diagnostics
    ("page_metric_outlier", "Statistical page-metric outlier", "diagnostics"),
    ("historical_regression", "Historical metric regression", "diagnostics"),
)

# --------------------------------------------------------------------------- #
# Planned issues: recognized technical-SEO problems not yet detected. Fields:
# (id, title, category, severity, recommendation, references). These make the
# coverage gaps explicit and form the detector backlog.
# --------------------------------------------------------------------------- #
_PLANNED: tuple[tuple[str, str, str, str, str, tuple[str, ...]], ...] = (
    # crawlability_indexing
    ("robots_txt_missing", "robots.txt missing", "crawlability_indexing", "low",
     "Publish a robots.txt; its absence is allowed but a valid file aids crawl control.",
     ("https://developers.google.com/search/docs/crawling-indexing/robots/intro",)),
    ("robots_blocks_resources", "robots.txt blocks CSS/JS needed to render", "crawlability_indexing", "high",
     "Allow crawling of resources required to render and index the page.",
     ("https://developers.google.com/search/docs/crawling-indexing/robots/intro",)),
    ("redirect_loop", "Redirect loop", "crawlability_indexing", "high",
     "Break the redirect cycle so the URL resolves to a single final destination.", ()),
    ("soft_404", "Soft 404 (200 response for a not-found page)", "crawlability_indexing", "high",
     "Return a real 404/410 for missing pages instead of a 200 with error content.",
     ("https://developers.google.com/search/docs/crawling-indexing/http-network-errors",)),
    ("meta_refresh_redirect", "Meta-refresh or JS redirect instead of HTTP 301", "crawlability_indexing", "medium",
     "Use a server-side 301 redirect rather than meta refresh or script redirects.", ()),
    ("missing_xml_sitemap", "XML sitemap missing", "crawlability_indexing", "medium",
     "Publish an XML sitemap and reference it from robots.txt.",
     ("https://developers.google.com/search/docs/crawling-indexing/sitemaps/overview",)),
    ("sitemap_invalid", "XML sitemap malformed or over limits", "crawlability_indexing", "medium",
     "Fix sitemap XML and keep each file within 50,000 URLs / 50 MB.",
     ("https://www.sitemaps.org/protocol.html",)),
    ("sitemap_url_noindex_conflict", "Sitemap lists noindex/blocked URLs", "crawlability_indexing", "medium",
     "List only canonical, indexable URLs in the sitemap.", ()),
    ("orphan_in_sitemap", "Sitemap URL not reachable by internal links", "crawlability_indexing", "low",
     "Add internal links to pages that only appear in the sitemap.", ()),
    ("url_parameter_duplication", "Duplicate content via URL parameters", "crawlability_indexing", "medium",
     "Canonicalize or block crawlable parameter permutations of the same content.", ()),
    ("faceted_navigation_crawl_waste", "Faceted-navigation crawl waste", "crawlability_indexing", "medium",
     "Control crawling of filter/sort combinations via canonical, robots or parameter rules.", ()),
    ("pagination_rel_missing", "Paginated series without clear sequencing", "crawlability_indexing", "low",
     "Ensure each paginated page is self-canonical and linked in sequence.", ()),
    # metadata / indexing duplication
    ("www_noncanonical_duplicate", "www and non-www both serve 200", "crawlability_indexing", "medium",
     "Redirect one host variant to the canonical host with a 301.", ()),
    ("trailing_slash_inconsistency", "Trailing-slash URL duplication", "crawlability_indexing", "low",
     "Standardize trailing slashes and 301-redirect the non-canonical form.", ()),
    ("title_truncation_risk", "Title likely truncated in SERP (pixel width)", "metadata", "low",
     "Keep the most important terms within the SERP pixel budget.", ()),
    ("multiple_viewport", "Multiple or conflicting viewport tags", "metadata", "low",
     "Declare exactly one responsive viewport meta tag.", ()),
    ("missing_open_graph", "Missing Open Graph / social share tags", "metadata", "low",
     "Add Open Graph and Twitter Card tags for predictable social previews.", ()),
    # structured data
    ("missing_structured_data", "No structured data on an eligible page", "structured_data", "low",
     "Add relevant schema.org types; validate with the Rich Results Test.",
     ("https://developers.google.com/search/docs/appearance/structured-data",)),
    ("structured_data_required_field_missing", "Structured data missing required properties", "structured_data", "medium",
     "Provide the required properties for the declared schema.org type.", ()),
    ("breadcrumb_markup_missing", "No BreadcrumbList structured data", "structured_data", "low",
     "Add BreadcrumbList markup reflecting the page's position in the hierarchy.", ()),
    # links
    ("redirecting_internal_link", "Internal link to a redirecting URL", "links", "low",
     "Point internal links at the final destination URL.", ()),
    ("internal_nofollow_misuse", "Internal links marked rel=nofollow", "links", "low",
     "Avoid nofollow on internal links you want crawled and consolidated.", ()),
    # security
    ("http_not_redirected_to_https", "HTTP not redirected to HTTPS", "security", "high",
     "301-redirect all HTTP URLs to their HTTPS equivalents.",
     ("https://developers.google.com/search/docs/crawling-indexing/https",)),
    ("invalid_tls_certificate", "Invalid or expired TLS certificate", "security", "high",
     "Install a valid, current certificate covering all served hostnames.", ()),
    ("missing_hsts", "HSTS header absent", "security", "low",
     "Send Strict-Transport-Security to enforce HTTPS on repeat visits.", ()),
    ("missing_security_headers", "Baseline security headers absent", "security", "low",
     "Add X-Content-Type-Options and a Content-Security-Policy as appropriate.", ()),
    # internationalization
    ("hreflang_no_return_tag", "hreflang without a reciprocal return tag", "internationalization", "medium",
     "Ensure each hreflang target links back to this URL (bidirectional).",
     ("https://developers.google.com/search/docs/specialty/international/localized-versions",)),
    ("hreflang_invalid_code", "Invalid hreflang language/region code", "internationalization", "low",
     "Use valid ISO 639-1 language and ISO 3166-1 Alpha-2 region codes.", ()),
    ("hreflang_missing_x_default", "No x-default hreflang", "internationalization", "low",
     "Add an x-default alternate for unmatched languages/regions where appropriate.", ()),
    # performance (lab/field detectors exist; these are structural, planned heuristics)
    ("render_blocking_resources", "Render-blocking CSS/JS", "performance", "medium",
     "Defer or inline critical resources to reduce render-blocking requests.", ()),
    ("large_dom_size", "Excessive DOM size", "performance", "low",
     "Reduce DOM node count to improve rendering and interaction performance.", ()),
    ("uncompressed_or_unminified_assets", "Uncompressed or unminified assets", "performance", "low",
     "Enable compression and minify CSS/JS to cut transfer size.", ()),
    ("images_not_next_gen_or_sized", "Images un-optimized or without dimensions", "performance", "low",
     "Serve appropriately sized next-gen images with width/height to limit layout shift.", ()),
    # mobile / rendering
    ("js_rendered_content_gap", "Primary content only present after JS execution", "mobile", "high",
     "Server-render or hydrate key content so it is present without client JS.", ()),
    ("intrusive_interstitial", "Intrusive interstitial on mobile", "mobile", "medium",
     "Avoid interstitials that block the main content on mobile entry.", ()),
)


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    title: str
    category: str
    severity: str
    impact: str
    status: str
    recommendation: str
    detector: str | None
    references: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "id": self.id, "title": self.title, "category": self.category,
            "severity": self.severity, "impact": self.impact, "status": self.status,
            "recommendation": self.recommendation, "detector": self.detector,
            "references": list(self.references),
        }


def _build() -> tuple[CatalogEntry, ...]:
    entries: list[CatalogEntry] = []
    for code, title, category in _IMPLEMENTED:
        severity, recommendation = RULES[code]
        entries.append(CatalogEntry(
            id=code, title=title, category=category, severity=severity,
            impact=impact_of(severity), status="implemented",
            recommendation=recommendation, detector=code,
        ))
    for code, title, category, severity, recommendation, refs in _PLANNED:
        entries.append(CatalogEntry(
            id=code, title=title, category=category, severity=severity,
            impact=impact_of(severity), status="planned",
            recommendation=recommendation, detector=None, references=tuple(refs),
        ))
    return tuple(entries)


CATALOG: tuple[CatalogEntry, ...] = _build()


def _index(key) -> MappingProxyType:
    out: dict[str, list[CatalogEntry]] = defaultdict(list)
    for entry in CATALOG:
        out[key(entry)].append(entry)
    return MappingProxyType({k: tuple(v) for k, v in out.items()})


BY_ID: MappingProxyType = MappingProxyType({e.id: e for e in CATALOG})
BY_CATEGORY: MappingProxyType = _index(lambda e: e.category)
BY_IMPACT: MappingProxyType = _index(lambda e: e.impact)
BY_STATUS: MappingProxyType = _index(lambda e: e.status)
BY_SEVERITY: MappingProxyType = _index(lambda e: e.severity)


def get(issue_id: str) -> CatalogEntry:
    """Return the entry for an id, or raise KeyError."""
    return BY_ID[issue_id]


def filter_entries(*, category: str | None = None, impact: str | None = None,
                   status: str | None = None, severity: str | None = None) -> list[CatalogEntry]:
    """Return catalog entries matching all provided facets, in catalog order."""
    return [
        e for e in CATALOG
        if (category is None or e.category == category)
        and (impact is None or e.impact == impact)
        and (status is None or e.status == status)
        and (severity is None or e.severity == severity)
    ]


def summary() -> dict:
    """Counts by category (with implemented/planned split) and overall tallies."""
    by_cat: dict[str, dict[str, int]] = {}
    for cat in CATEGORIES:
        entries = BY_CATEGORY.get(cat, ())
        by_cat[cat] = {
            "total": len(entries),
            "implemented": sum(e.status == "implemented" for e in entries),
            "planned": sum(e.status == "planned" for e in entries),
            "major": sum(e.impact == "major" for e in entries),
            "minor": sum(e.impact == "minor" for e in entries),
        }
    return {
        "total": len(CATALOG),
        "implemented": len(BY_STATUS.get("implemented", ())),
        "planned": len(BY_STATUS.get("planned", ())),
        "major": len(BY_IMPACT.get("major", ())),
        "minor": len(BY_IMPACT.get("minor", ())),
        "by_category": by_cat,
    }


def to_dict() -> dict:
    """The whole catalog plus prebuilt indexes, ready for JSON and parser lookup."""
    return {
        "version": 1,
        "impact_rule": "major = severity in {high, medium}; minor = {low, info}",
        "categories": dict(CATEGORIES),
        "issues": [e.to_dict() for e in CATALOG],
        "index": {
            "by_id": {e.id: i for i, e in enumerate(CATALOG)},
            "by_category": {c: [e.id for e in v] for c, v in BY_CATEGORY.items()},
            "by_impact": {c: [e.id for e in v] for c, v in BY_IMPACT.items()},
            "by_status": {c: [e.id for e in v] for c, v in BY_STATUS.items()},
            "by_severity": {c: [e.id for e in v] for c, v in BY_SEVERITY.items()},
        },
        "summary": summary(),
        "disclaimer": (
            "Severity and impact are advisory heuristics, not search-engine ranking "
            "requirements. 'planned' issues are recognized problems not yet detected."
        ),
    }


def to_markdown() -> str:
    s = summary()
    lines = [
        "# Technical SEO issue catalog",
        "",
        f"- Issues: **{s['total']}** ({s['implemented']} implemented, {s['planned']} planned)",
        f"- Impact: **{s['major']}** major · **{s['minor']}** minor",
        f"- Categories: **{len(CATEGORIES)}**",
        "",
        "Impact rule: `major = severity in {high, medium}`, `minor = {low, info}`.",
        "",
        "## Coverage by category",
        "",
        "| Category | Total | Implemented | Planned | Major | Minor |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for cat, title in CATEGORIES.items():
        c = s["by_category"][cat]
        lines.append(f"| `{cat}` | {c['total']} | {c['implemented']} | {c['planned']} "
                     f"| {c['major']} | {c['minor']} |")
    for cat, title in CATEGORIES.items():
        lines += ["", f"## {cat}", "", f"_{title}_", "",
                  "| ID | Title | Severity | Impact | Status |",
                  "| --- | --- | --- | --- | --- |"]
        for e in BY_CATEGORY.get(cat, ()):
            lines.append(f"| `{e.id}` | {e.title} | {e.severity} | {e.impact} | {e.status} |")
    lines.append("")
    return "\n".join(lines)
