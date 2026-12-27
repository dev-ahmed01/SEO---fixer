# Technical SEO issue catalog

- Issues: **102** (77 implemented, 25 planned)
- Impact: **46** major · **56** minor
- Categories: **11**

Impact rule: `major = severity in {high, medium}`, `minor = {low, info}`.

## Coverage by category

| Category | Total | Implemented | Planned | Major | Minor |
| --- | --- | --- | --- | --- | --- |
| `crawlability_indexing` | 30 | 19 | 11 | 17 | 13 |
| `metadata` | 15 | 13 | 2 | 5 | 10 |
| `content` | 14 | 14 | 0 | 3 | 11 |
| `structured_data` | 9 | 6 | 3 | 3 | 6 |
| `links` | 4 | 2 | 2 | 2 | 2 |
| `accessibility` | 2 | 2 | 0 | 1 | 1 |
| `security` | 5 | 4 | 1 | 3 | 2 |
| `internationalization` | 4 | 4 | 0 | 2 | 2 |
| `performance` | 7 | 3 | 4 | 3 | 4 |
| `mobile` | 10 | 8 | 2 | 6 | 4 |
| `diagnostics` | 2 | 2 | 0 | 1 | 1 |

## crawlability_indexing

_Crawling, status codes, redirects, canonicalization and indexability_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `fetch_failed` | Page could not be fetched | high | major | implemented |
| `http_error` | HTTP error status (4xx/5xx) | high | major | implemented |
| `unexpected_status` | Unexpected non-200 status | medium | major | implemented |
| `redirected` | Internal link resolves through a redirect | low | minor | implemented |
| `robots_blocked` | URL disallowed by robots.txt | info | minor | implemented |
| `noindex` | Noindex directive present | info | minor | implemented |
| `nofollow` | Page-wide nofollow directive | info | minor | implemented |
| `missing_canonical` | Missing canonical URL | medium | major | implemented |
| `multiple_canonicals` | Conflicting multiple canonical tags | high | major | implemented |
| `external_canonical` | Canonical points to another domain | medium | major | implemented |
| `nonself_canonical` | Canonical differs from the fetched URL | low | minor | implemented |
| `deep_redirect_chain` | Deep redirect chain | medium | major | implemented |
| `pagination_depth` | Pagination page with no onward links | low | minor | implemented |
| `excessive_pagination` | Excessive pagination in the crawl sample | low | minor | implemented |
| `unlinked_in_sample` | Page unlinked within the crawl sample | low | minor | implemented |
| `render_failed` | Browser rendering failed | low | minor | implemented |
| `soft_404` | Soft 404 (200 response for a not-found page) | medium | major | implemented |
| `meta_refresh_redirect` | Meta-refresh redirect instead of HTTP 301 | medium | major | implemented |
| `trailing_slash_inconsistency` | Trailing-slash URL duplication | low | minor | implemented |
| `robots_txt_missing` | robots.txt missing | low | minor | planned |
| `robots_blocks_resources` | robots.txt blocks CSS/JS needed to render | high | major | planned |
| `redirect_loop` | Redirect loop | high | major | planned |
| `missing_xml_sitemap` | XML sitemap missing | medium | major | planned |
| `sitemap_invalid` | XML sitemap malformed or over limits | medium | major | planned |
| `sitemap_url_noindex_conflict` | Sitemap lists noindex/blocked URLs | medium | major | planned |
| `orphan_in_sitemap` | Sitemap URL not reachable by internal links | low | minor | planned |
| `url_parameter_duplication` | Duplicate content via URL parameters | medium | major | planned |
| `faceted_navigation_crawl_waste` | Faceted-navigation crawl waste | medium | major | planned |
| `pagination_rel_missing` | Paginated series without clear sequencing | low | minor | planned |
| `www_noncanonical_duplicate` | www and non-www both serve 200 | medium | major | planned |

## metadata

_Title, meta description, headings, language and viewport tags_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `missing_title` | Missing HTML title | high | major | implemented |
| `short_title` | Title shorter than recommended | low | minor | implemented |
| `long_title` | Title longer than recommended | low | minor | implemented |
| `missing_description` | Missing meta description | medium | major | implemented |
| `short_description` | Meta description shorter than recommended | low | minor | implemented |
| `long_description` | Meta description longer than recommended | low | minor | implemented |
| `missing_h1` | Missing H1 heading | medium | major | implemented |
| `multiple_h1` | Multiple H1 headings | low | minor | implemented |
| `missing_html_lang` | Missing html lang attribute | low | minor | implemented |
| `missing_viewport` | Missing responsive viewport tag | medium | major | implemented |
| `multiple_viewport` | Multiple or conflicting viewport tags | low | minor | implemented |
| `duplicate_title` | Duplicate title across pages | medium | major | implemented |
| `duplicate_description` | Duplicate meta description across pages | low | minor | implemented |
| `title_truncation_risk` | Title likely truncated in SERP (pixel width) | low | minor | planned |
| `missing_open_graph` | Missing Open Graph / social share tags | low | minor | planned |

## content

_Content depth, duplication, structure, readability and keyword targeting_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `thin_content` | Thin content | low | minor | implemented |
| `low_content_score` | Low heuristic content-quality score | low | minor | implemented |
| `long_paragraphs` | Overly long paragraphs | low | minor | implemented |
| `heading_level_jump` | Skipped heading level | low | minor | implemented |
| `sparse_subheadings` | Long page without subheadings | low | minor | implemented |
| `low_text_html_ratio` | Low text-to-HTML ratio | low | minor | implemented |
| `repeated_boilerplate` | Mostly repeated boilerplate text | low | minor | implemented |
| `identical_body` | Identical body text across pages | medium | major | implemented |
| `keyword_missing_title` | Target keyword absent from title | low | minor | implemented |
| `keyword_missing_h1` | Target keyword absent from H1 | low | minor | implemented |
| `keyword_absent_body` | Target keyword absent from body | medium | major | implemented |
| `keyword_stuffing` | Unnatural keyword repetition | medium | major | implemented |
| `target_keyword_overlap` | Multiple pages target the same keyword | info | minor | implemented |
| `competitor_topic_gap` | Topic terms common in competitor sample | info | minor | implemented |

## structured_data

_JSON-LD / schema.org structured-data syntax and validity_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `jsonld_malformed` | Malformed JSON-LD | medium | major | implemented |
| `jsonld_oversized` | Oversized JSON-LD block | info | minor | implemented |
| `jsonld_invalid_root` | Invalid JSON-LD root value | medium | major | implemented |
| `jsonld_missing_context` | JSON-LD missing @context | low | minor | implemented |
| `jsonld_missing_type` | JSON-LD item missing @type | low | minor | implemented |
| `jsonld_unrecognized_context` | Non-schema.org JSON-LD context | info | minor | implemented |
| `missing_structured_data` | No structured data on an eligible page | low | minor | planned |
| `structured_data_required_field_missing` | Structured data missing required properties | medium | major | planned |
| `breadcrumb_markup_missing` | No BreadcrumbList structured data | low | minor | planned |

## links

_Internal and external link integrity_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `broken_internal_link` | Broken internal link | high | major | implemented |
| `broken_external_link` | Broken external link | medium | major | implemented |
| `redirecting_internal_link` | Internal link to a redirecting URL | low | minor | planned |
| `internal_nofollow_misuse` | Internal links marked rel=nofollow | low | minor | planned |

## accessibility

_Accessible names and alternative text that also affect SEO_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `images_missing_alt` | Images without alt text | medium | major | implemented |
| `empty_anchor` | Link without an accessible name | low | minor | implemented |

## security

_Transport security and mixed content_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `mixed_content` | Mixed (HTTP) content on an HTTPS page | medium | major | implemented |
| `http_not_redirected_to_https` | HTTP not redirected to HTTPS | high | major | implemented |
| `missing_hsts` | HSTS header absent | low | minor | implemented |
| `missing_security_headers` | Baseline security headers absent | low | minor | implemented |
| `invalid_tls_certificate` | Invalid or expired TLS certificate | high | major | planned |

## internationalization

_hreflang and multi-regional/multilingual signals_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `hreflang_missing_href` | hreflang alternate without href | medium | major | implemented |
| `hreflang_invalid_code` | Invalid hreflang language/region code | low | minor | implemented |
| `hreflang_missing_x_default` | No x-default hreflang | low | minor | implemented |
| `hreflang_no_return_tag` | hreflang without a reciprocal return tag | medium | major | implemented |

## performance

_Core Web Vitals (field) and Lighthouse (lab) performance_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `pagespeed_unavailable` | PageSpeed data unavailable | info | minor | implemented |
| `low_lab_performance` | Low Lighthouse lab performance | medium | major | implemented |
| `field_vital_needs_review` | Core Web Vitals field metric needs review | medium | major | implemented |
| `render_blocking_resources` | Render-blocking CSS/JS | medium | major | planned |
| `large_dom_size` | Excessive DOM size | low | minor | planned |
| `uncompressed_or_unminified_assets` | Uncompressed or unminified assets | low | minor | planned |
| `images_not_next_gen_or_sized` | Images un-optimized or without dimensions | low | minor | planned |

## mobile

_Mobile rendering, parity and usability_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `mobile_http_error` | Mobile user-agent HTTP error | high | major | implemented |
| `mobile_redirect_mismatch` | Mobile-only redirect mismatch | medium | major | implemented |
| `mobile_content_parity` | Mobile/desktop content parity gap | medium | major | implemented |
| `mobile_horizontal_overflow` | Mobile horizontal overflow | medium | major | implemented |
| `small_touch_targets` | Touch targets too small | low | minor | implemented |
| `small_mobile_text` | Mobile text too small | low | minor | implemented |
| `mobile_check_unavailable` | Mobile check unavailable | info | minor | implemented |
| `unsupported_mobile_media` | Unsupported mobile media embed | low | minor | implemented |
| `js_rendered_content_gap` | Primary content only present after JS execution | high | major | planned |
| `intrusive_interstitial` | Intrusive interstitial on mobile | medium | major | planned |

## diagnostics

_Statistical anomaly and regression flags for human review_

| ID | Title | Severity | Impact | Status |
| --- | --- | --- | --- | --- |
| `page_metric_outlier` | Statistical page-metric outlier | info | minor | implemented |
| `historical_regression` | Historical metric regression | medium | major | implemented |

