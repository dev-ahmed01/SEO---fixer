"""Selective issue detectors with stable IDs, severity, and remediation guidance."""
from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import urlsplit, urlunsplit

from seo_fixer.foundation.core import Audit, Issue, Page, normalize_url, same_host

# A 200 page whose title reads like a not-found page (soft 404).
SOFT_404_RE = re.compile(
    r"\b(404|page not found|not found|no longer (?:exists|available)"
    r"|does ?n'?t exist|cannot be found)\b", re.I)
# Valid hreflang: ISO 639-1/2 language with optional ISO 3166-1 Alpha-2 region.
HREFLANG_RE = re.compile(r"^[a-z]{2,3}(-[a-z]{2})?$", re.I)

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
    "thin_content": ("low", "Ensure the page has enough unique, helpful content for its purpose."),
    "images_missing_alt": ("medium", "Provide appropriate alt text for informative images; use empty alt for decorative ones."),
    "empty_anchor": ("low", "Give links discernible text or an accessible label."),
    "mixed_content": ("medium", "Serve page resources over HTTPS."),
    "hreflang_missing_href": ("medium", "Give each alternate hreflang a valid destination URL."),
    "hreflang_invalid_code": ("low", "Use valid ISO 639-1 language codes with optional ISO 3166-1 Alpha-2 region codes in hreflang."),
    "hreflang_missing_x_default": ("low", "Add an x-default hreflang alternate for unmatched languages or regions where appropriate."),
    "hreflang_no_return_tag": ("medium", "Ensure each hreflang alternate links back to this URL (bidirectional)."),
    "soft_404": ("medium", "Return a real 404 or 410 for missing pages instead of a 200 response with not-found content."),
    "meta_refresh_redirect": ("medium", "Use a server-side 301 redirect instead of a meta refresh or script redirect."),
    "multiple_viewport": ("low", "Declare exactly one responsive viewport meta tag."),
    "trailing_slash_inconsistency": ("low", "Standardize trailing slashes and 301-redirect the non-canonical variant."),
    "http_not_redirected_to_https": ("high", "301-redirect all HTTP URLs to their HTTPS equivalents."),
    "missing_hsts": ("low", "Send a Strict-Transport-Security header to enforce HTTPS on repeat visits."),
    "missing_security_headers": ("low", "Add X-Content-Type-Options (and a Content-Security-Policy as appropriate)."),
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


def detect(audit: Audit, enabled: set[str] | None = None) -> list[Issue]:
    if enabled is not None:
        unknown = enabled - RULES.keys()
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
            if len(p.title) < 30:
                add("short_title", p, f"Title has {len(p.title)} characters.", p.title)
            if len(p.title) > 60:
                add("long_title", p, f"Title has {len(p.title)} characters.", p.title)
            titles[p.title.casefold().strip()].append(p)
        if not p.description:
            add("missing_description", p, "Meta description is missing.")
        else:
            if len(p.description) < 70:
                add("short_description", p, f"Description has {len(p.description)} characters.")
            if len(p.description) > 160:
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
        if p.word_count < 150:
            add("thin_content", p, f"Page contains approximately {p.word_count} words.")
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
        if p.hreflang:
            for h in p.hreflang:
                lang = (h.get("lang") or "").strip()
                if lang and lang.lower() != "x-default" and not HREFLANG_RE.match(lang):
                    add("hreflang_invalid_code", p, f"Invalid hreflang value '{lang}'.", lang)
                    break
            if len(p.hreflang) >= 2 and not any(
                (h.get("lang") or "").strip().lower() == "x-default" for h in p.hreflang
            ):
                add("hreflang_missing_x_default", p, "hreflang set has no x-default alternate.")
        if p.status == 200 and p.title and SOFT_404_RE.search(p.title):
            add("soft_404", p, "Page returns HTTP 200 but the title reads like a not-found page.", p.title)
        if p.meta_refresh:
            add("meta_refresh_redirect", p,
                "Page performs a meta-refresh redirect instead of an HTTP redirect.", p.meta_refresh)
        if p.viewport_count > 1:
            add("multiple_viewport", p, f"{p.viewport_count} viewport meta tags found.")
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

    # Both trailing-slash variants of the same path reachable with 200.
    present = {
        p.url for p in audit.pages
        if p.status == 200 and "html" in p.content_type.lower()
    }
    for p in audit.pages:
        if p.status != 200 or "html" not in p.content_type.lower():
            continue
        parts = urlsplit(p.url)
        if not parts.path or parts.path == "/":
            continue
        alt_path = parts.path[:-1] if parts.path.endswith("/") else parts.path + "/"
        alt = urlunsplit((parts.scheme, parts.netloc, alt_path, parts.query, ""))
        if alt in present:
            add("trailing_slash_inconsistency", p,
                "Both trailing-slash and non-slash variants return 200.", alt)

    # hreflang reciprocity: a crawled alternate that does not link back.
    def _norm(value: str, base: str) -> str | None:
        try:
            return normalize_url(value, base)
        except ValueError:
            return None

    identities: dict[str, set[str]] = {}
    declared: dict[str, set[str]] = {}
    for p in audit.pages:
        identities[p.url] = {p.url} | ({p.final_url} if p.final_url else set())
        hrefs = {n for h in p.hreflang if h.get("href")
                 for n in (_norm(h["href"], p.url),) if n}
        declared[p.url] = hrefs
    identity_to_page: dict[str, str] = {}
    for p in audit.pages:
        for ident in identities[p.url]:
            identity_to_page.setdefault(ident, p.url)
    for p in audit.pages:
        for h in p.hreflang:
            href, lang = h.get("href"), (h.get("lang") or "").strip().lower()
            if not href or lang == "x-default":
                continue
            target = _norm(href, p.url)
            if target is None or target in identities[p.url]:
                continue
            target_page = identity_to_page.get(target)
            if target_page is None:
                continue  # alternate not crawled; cannot verify reciprocity
            if not (identities[p.url] & declared.get(target_page, set())):
                add("hreflang_no_return_tag", p,
                    "An hreflang alternate does not link back to this URL.", target)
                break

    # Transport security. HTTP-without-redirect is a per-page signal; HSTS and the
    # baseline response headers are host-level, so they are judged once on the start
    # page rather than repeated for every URL on the same host.
    for p in audit.pages:
        if p.status == 200 and urlsplit(p.final_url or p.url).scheme == "http":
            add("http_not_redirected_to_https", p,
                "Served over HTTP with a 200 response and no redirect to HTTPS.",
                p.final_url or p.url)

    start_page = next(
        (p for p in audit.pages if audit.start_url in (p.url, p.final_url)), None)
    if start_page is None and audit.pages:
        start_page = audit.pages[0]
    if (start_page is not None and start_page.status == 200
            and urlsplit(start_page.final_url or start_page.url).scheme == "https"):
        hdrs = start_page.headers or {}
        if "strict-transport-security" not in hdrs:
            add("missing_hsts", start_page,
                "No Strict-Transport-Security header on the HTTPS start page.")
        if "x-content-type-options" not in hdrs:
            add("missing_security_headers", start_page,
                "Baseline security header X-Content-Type-Options absent on the start page.")

    return sorted(issues, key=lambda issue: (
        {"high": 0, "medium": 1, "low": 2, "info": 3}[issue.severity],
        issue.code, issue.url, issue.evidence
    ))
