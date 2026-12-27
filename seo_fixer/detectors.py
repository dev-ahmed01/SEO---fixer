"""Selective issue detectors with stable IDs, severity, and remediation guidance."""
from __future__ import annotations

from collections import defaultdict

from .core import Audit, Issue, Page, same_host
from .detector_registry import (
    DetectorConfig,
    DetectorSpec,
    build_catalog,
    custom_detectors,
    known_codes,
)

# Advisory thresholds are heuristics, not search-engine ranking requirements.
RULES: dict[str, tuple[str, str]] = {

    "jsonld_malformed": ("medium", "Repair malformed JSON-LD syntax and test with a structured-data validator."),
    "jsonld_oversized": ("info", "Review unusually large JSON-LD blocks separately."),
    "jsonld_invalid_root": ("medium", "Use JSON objects or arrays of objects for JSON-LD."),
    "jsonld_missing_context": ("low", "Declare @context when this is a standalone JSON-LD description."),
    "jsonld_missing_type": ("low", "Review whether this structured-data item needs @type."),
    "jsonld_unrecognized_context": ("info", "Review this non-schema.org context for intended consumers."),
    "fetch_failed": ("high", "Inspect DNS, TLS and server access logs; retry this URL."),
    "http_error": ("high", "Restore the page or permanently redirect to a relevant live URL."),
    "unexpected_status": ("medium", "Check whether a non-200 success or redirect response is intentional."),
    "redirected": ("low", "Update internal links to point directly to the final canonical URL."),
    "robots_blocked": ("info", "Review robots.txt only if this URL should be discoverable."),
    "missing_title": ("high", "Write a unique, descriptive HTML title for this page."),
    "short_title": ("low", "Consider adding useful context to the page title."),
    "long_title": ("low", "Consider shortening the title while keeping its most important terms."),
    "missing_description": ("medium", "Write a unique meta description that accurately summarizes the page."),
    "short_description": ("low", "Consider a more informative meta description."),
    "long_description": ("low", "Consider making the meta description more concise."),
    "missing_h1": ("medium", "Add a clear primary heading reflecting the page content."),
    "multiple_h1": ("low", "Review the heading hierarchy and avoid ambiguous primary headings."),
    "missing_canonical": ("medium", "Add an absolute canonical URL when canonicalization is needed."),
    "multiple_canonicals": ("high", "Provide one unambiguous rel=canonical URL."),
    "external_canonical": ("medium", "Verify this cross-domain canonical is intentional."),
    "nonself_canonical": ("low", "Confirm the canonical target is the preferred indexable page."),
    "noindex": ("info", "Confirm this intentional exclusion from search results."),
    "nofollow": ("info", "Confirm the page-wide nofollow directive is intentional."),
    "missing_html_lang": ("low", "Set an appropriate language code on the html element."),
    "missing_viewport": ("medium", "Add a responsive viewport meta tag for mobile browsers."),
    "slow_response": ("medium", "Investigate server/CDN latency and caching for this URL; compare against representative samples."),
    "noindex_inlinked": ("medium", "Remove internal links to this noindex URL (or make it indexable) so link flow is not wasted."),
    "thin_content": ("low", "Ensure the page has enough unique, helpful content for its purpose."),
    "images_missing_alt": ("medium", "Provide appropriate alt text for informative images; use empty alt for decorative ones."),
    "empty_anchor": ("low", "Give links discernible text or an accessible label."),
    "mixed_content": ("medium", "Serve page resources over HTTPS."),
    "hreflang_missing_href": ("medium", "Give each alternate hreflang a valid destination URL."),
    "broken_internal_link": ("high", "Replace or repair links to missing or failing internal URLs."),
    "broken_external_link": ("medium", "Update or remove links returning a confirmed 404 or 410."),
    "duplicate_title": ("medium", "Differentiate page titles based on each page's search intent."),
    "duplicate_description": ("low", "Write page-specific descriptions rather than reusing boilerplate."),
    "render_failed": ("low", "Check JavaScript/browser errors and compare server-rendered HTML."),
    "low_content_score": ("low", "Review the underlying content metrics; this is a heuristic, not a ranking score."),
    "long_paragraphs": ("low", "Break long paragraphs into readable sections where appropriate."),
    "heading_level_jump": ("low", "Review sequential heading level jumps for readability and accessibility."),
    "sparse_subheadings": ("low", "Consider descriptive H2 sections on substantial articles."),
    "low_text_html_ratio": ("low", "Review whether substantial markup is obscuring useful primary content."),
    "repeated_boilerplate": ("low", "Add useful page-specific content rather than relying largely on repeated text."),
    "identical_body": ("medium", "Review duplicated body text and use canonicalization only when appropriate."),
    "keyword_missing_title": ("low", "Consider referring to the intended topic in the title naturally."),
    "keyword_missing_h1": ("low", "Review whether the primary heading conveys the target topic."),
    "keyword_absent_body": ("medium", "Ensure content addresses the assigned target topic."),
    "keyword_stuffing": ("medium", "Reduce unnatural repetition; density is not a search-engine target."),
    "target_keyword_overlap": ("info", "Review whether multiple URLs intentionally target the same keyword."),
    "competitor_topic_gap": ("info", "Evaluate suggested competitor topic terms for relevance before adding."),
    "unlinked_in_sample": ("low", "Compare crawled links with sitemap and analytics before concluding a page is orphaned."),
    "deep_redirect_chain": ("medium", "Update internal links to final canonical destinations."),
    "pagination_depth": ("low", "Review pagination, indexing and navigability."),
    "excessive_pagination": ("low", "Review extensive paginated archives and crawlability."),
    "unsupported_mobile_media": ("low", "Review Flash/media embeds and ensure browser-compatible replacements."),
    "pagespeed_unavailable": ("info", "Check API access, quotas and retry later."),
    "low_lab_performance": ("medium", "Inspect Lighthouse recommendations and representative sample runs."),
    "field_vital_needs_review": ("medium", "Review field LCP, INP and CLS in the appropriate device segment."),
    "mobile_http_error": ("high", "Check mobile user-agent serving and routing."),
    "mobile_redirect_mismatch": ("medium", "Avoid mobile-only redirects to unrelated pages."),
    "mobile_content_parity": ("medium", "Compare key content exposed on desktop and mobile."),
    "mobile_horizontal_overflow": ("medium", "Ensure layout fits the mobile viewport."),
    "small_touch_targets": ("low", "Review touch-target hit areas manually."),
    "small_mobile_text": ("low", "Review text legibility at typical mobile widths."),
    "mobile_check_unavailable": ("info", "Inspect optional Chromium install and browser worker networking."),
    "page_metric_outlier": ("info", "Compare unusual pages against their page type before changes."),
    "historical_regression": ("medium", "Review previous and current snapshots before making changes."),

}


def catalog() -> list[DetectorSpec]:
    """Every known detector, enriched with description, impact, effort and page
    types, including any registered custom detectors. See detector_registry."""
    return build_catalog(RULES)


def detect(audit: Audit, enabled: set[str] | None = None,
           config: DetectorConfig | None = None) -> list[Issue]:
    config = config or DetectorConfig()
    if enabled is not None:
        unknown = enabled - known_codes(RULES)
        if unknown:
            raise ValueError("Unknown detectors: " + ", ".join(sorted(unknown)))
    issues: list[Issue] = []
    statuses: dict[str, int] = {}
    for page in audit.pages:
        statuses[page.url] = page.status
        if page.final_url:
            statuses[page.final_url] = page.status

    def add(code: str, page: Page, message: str, evidence: str = "") -> None:
        if enabled is not None and code not in enabled:
            return
        severity, fix = RULES[code]
        issues.append(Issue(code, severity, page.url, message, fix, evidence))

    titles: dict[str, list[Page]] = defaultdict(list)
    descriptions: dict[str, list[Page]] = defaultdict(list)
    targets: dict[str, list[Page]] = defaultdict(list)
    for p in audit.pages:
        if p.error == "blocked_by_robots":
            add("robots_blocked", p, "URL disallowed by robots.txt.")
            continue
        if p.error:
            add("fetch_failed", p, "URL could not be fetched.", p.error)
            continue
        if p.status >= 400:
            add("http_error", p, f"Page responded with HTTP {p.status}.", str(p.status))
            continue
        if p.status != 200:
            add("unexpected_status", p, f"Non-200 response: HTTP {p.status}.")
        if p.redirects:
            add("redirected", p, f"Page redirected {p.redirects} time(s).", p.final_url)
        if "html" not in p.content_type.lower():
            continue
        if p.render_error:
            add("render_failed", p, "Browser rendering failed; HTTP HTML was analyzed.", p.render_error)
        if not p.title:
            add("missing_title", p, "HTML title is missing.")
        else:
            if len(p.title) < config.title_min_length:
                add("short_title", p, f"Title has {len(p.title)} characters.", p.title)
            if len(p.title) > config.title_max_length:
                add("long_title", p, f"Title has {len(p.title)} characters.", p.title)
            titles[p.title.casefold().strip()].append(p)
        if not p.description:
            add("missing_description", p, "Meta description is missing.")
        else:
            if len(p.description) < config.description_min_length:
                add("short_description", p, f"Description has {len(p.description)} characters.")
            if len(p.description) > config.description_max_length:
                add("long_description", p, f"Description has {len(p.description)} characters.")
            descriptions[p.description.casefold().strip()].append(p)
        if not p.h1:
            add("missing_h1", p, "No H1 heading found.")
        if len(p.h1) > 1:
            add("multiple_h1", p, f"{len(p.h1)} H1 headings found.")
        if not p.canonicals:
            add("missing_canonical", p, "No canonical URL found.")
        elif len(p.canonicals) > 1:
            add("multiple_canonicals", p, "Multiple canonical links found.", ", ".join(p.canonicals[:3]))
        for canonical in p.canonicals:
            if not same_host(canonical, audit.start_url):
                add("external_canonical", p, "Canonical points outside this site.", canonical)
            elif canonical != p.final_url:
                add("nonself_canonical", p, "Canonical differs from fetched URL.", canonical)
        directives = {part.strip() for part in p.robots.replace(";", ",").split(",")}
        if "noindex" in directives or any(d.startswith("noindex") for d in directives):
            add("noindex", p, "Page contains an indexing exclusion directive.", p.robots)
        if "nofollow" in directives:
            add("nofollow", p, "Page contains a page-wide nofollow directive.", p.robots)
        if not p.language:
            add("missing_html_lang", p, "HTML lang attribute is missing.")
        if not p.viewport:
            add("missing_viewport", p, "Mobile viewport meta tag is missing.")
        if p.word_count < config.thin_content_min_words:
            add("thin_content", p, f"Page contains approximately {p.word_count} words.")
        if config.slow_response_ms and p.elapsed_ms and p.elapsed_ms > config.slow_response_ms:
            add("slow_response", p, f"Server responded in {p.elapsed_ms} ms.",
                f"threshold {config.slow_response_ms} ms")
        if p.images_without_alt:
            add("images_missing_alt", p, f"{len(p.images_without_alt)} images have no alt attribute.",
                ", ".join(p.images_without_alt[:5]))
        if p.empty_anchor_urls:
            add("empty_anchor", p, f"{len(p.empty_anchor_urls)} links have no accessible name.",
                ", ".join(p.empty_anchor_urls[:5]))
        if p.mixed_content_urls:
            add("mixed_content", p, f"{len(p.mixed_content_urls)} HTTP resources on HTTPS page.",
                ", ".join(p.mixed_content_urls[:5]))
        if any(not h.get("href") for h in p.hreflang):
            add("hreflang_missing_href", p, "Some hreflang alternatives lack an href.")
        if p.content:
            c = p.content
            if c["quality_score"] is not None and c["quality_score"] < 45:
                add("low_content_score", p, f"Heuristic content score is {c['quality_score']}/100.")
            if c["long_paragraphs"]:
                add("long_paragraphs", p, f"{c['long_paragraphs']} paragraphs exceed 180 words.")
            if c["heading_level_jumps"]:
                add("heading_level_jump", p, f"{c['heading_level_jumps']} heading level jumps detected.")
            if c["word_count"] >= 300 and not c["heading_counts"]["h2"]:
                add("sparse_subheadings", p, "Long page has no H2 subheading.")
            if c["word_count"] >= 100 and c["text_html_ratio"] < .08:
                add("low_text_html_ratio", p, "Body text contributes less than 8% of HTML bytes.")
            if c["boilerplate_ratio"] >= .65 and c["word_count"] >= 150:
                add("repeated_boilerplate", p, "Most paragraphs recur across crawled pages.")
            if c["exact_duplicate_urls"]:
                add("identical_body", p, "Another crawled URL has identical normalized body text.",
                    ", ".join(c["exact_duplicate_urls"][:5]))
            for keyword, details in c["keywords"].items():
                targets[keyword.casefold()].append(p)
                if not details["in_title"]:
                    add("keyword_missing_title", p, f"Title does not mention assigned keyword '{keyword}'.")
                if not details["in_h1"]:
                    add("keyword_missing_h1", p, f"H1 does not mention assigned keyword '{keyword}'.")
                if not details["occurrences"]:
                    add("keyword_absent_body", p, f"Body does not mention assigned keyword '{keyword}'.")
                if details["density_percent"] >= 5 and details["occurrences"] >= 5:
                    add("keyword_stuffing", p, f"Keyword '{keyword}' appears unusually often.",
                        f"{details['density_percent']}% heuristic density")
            for gap in c.get("competitor_gaps", []):
                if len(gap["potential_topic_gaps"]) >= 4:
                    add("competitor_topic_gap", p, "Competitor sample frequently uses terms absent from this page.",
                        ", ".join(gap["potential_topic_gaps"][:8]))
        for link in p.links:
            if same_host(link.url, audit.start_url):
                code = statuses.get(link.url)
                if code is not None and code >= 400:
                    add("broken_internal_link", p, f"Internal link returns HTTP {code}.", link.url)
            elif audit.external_status.get(link.url) in {404, 410}:
                add("broken_external_link", p, "External link points to a missing resource.", link.url)

    for group, code, label in (
        (titles, "duplicate_title", "title"),
        (descriptions, "duplicate_description", "meta description"),
    ):
        for pages in group.values():
            if len(pages) > 1:
                for p in pages:
                    add(code, p, f"Same {label} appears on {len(pages)} crawled pages.",
                        ", ".join(other.url for other in pages[:4]))
    for keyword, pages in targets.items():
        if len(pages) > 1:
            for p in pages:
                add("target_keyword_overlap", p, f"{len(pages)} pages share assigned target keyword '{keyword}'.")
    for spec, detector in custom_detectors():
        if enabled is not None and spec.code not in enabled:
            continue
        for produced in detector(audit, config):
            if not isinstance(produced, Issue):
                raise TypeError(f"Custom detector '{spec.code}' must yield Issue objects")
            if produced.code != spec.code:
                raise ValueError(
                    f"Custom detector '{spec.code}' emitted mismatched code '{produced.code}'")
            issues.append(produced)
    return sorted(issues, key=lambda issue: (
        {"high": 0, "medium": 1, "low": 2, "info": 3}[issue.severity],
        issue.code, issue.url, issue.evidence
    ))
