# Crawler and extractor

`seo_fixer/crawler.py` is a bounded async crawler built on `httpx`. It fetches
HTML, follows a limited number of redirects, respects `robots.txt`, and hands
each response to the HTML extractor in `seo_fixer/core.py`. Browser rendering
is optional and opt-in through the `playwright` extra.

This document covers what the crawler extracts, the knobs that control it, and
the telemetry it emits. The companion component for signal generation is the
detector catalog in `seo_fixer/detectors.py`.

## Configuration

Set through `CrawlConfig` (see the dataclass for exact types and bounds):

| Field | Default | What it controls |
| --- | --- | --- |
| `start_url` | required | Seed URL. Must be absolute `http(s)`. |
| `max_pages` | `100` | Hard cap on distinct URLs fetched (1–100 000). |
| `max_depth` | `3` | Link-graph depth from the seed (0–50). |
| `concurrency` | `3` | Worker count (1–20). |
| `delay` | `1.0` s | Minimum pacing between requests to the same host. |
| `timeout` | `15.0` s | Per-request timeout (1–120). |
| `user_agent` | `SEO-Fixer/0.4 (…)` | Overridable UA; used for the robots lookup too. |
| `render_js` | `False` | If true, re-render each HTML page with Playwright. |
| `check_external` | `False` | Opt-in link check for the first N external URLs. |
| `external_limit` | `50` | Upper bound on external link checks (0–5000). |
| `allow_private` | `False` | Permit private, loopback, and reserved IPs (tests). |
| `priority_scores` | `None` | Optional URL → float priority for discovery order. |
| `sitemap_mode` | `"none"` | `generic` reads `/sitemap.xml`; `wordpress` adds `/wp-sitemap.xml`. |

The crawler enforces an SSRF guard (`validate_target`) at every hop, including
each step of a redirect chain. It fails closed on a non-404 `robots.txt`
response.

Response bodies larger than 2 MB are rejected. HTML extraction only runs on
2xx responses whose `content-type` contains `html`.

## Extracted page fields

The extractor returns a `Page` (`seo_fixer/core.py`) with the fields below.
Every list is capped to keep audits bounded; in particular, image details are
capped at 500 entries, paragraphs at 400.

**Head and directives**

- `title` — inner text of `<title>`.
- `description` — content of `<meta name="description">`.
- `canonicals` — all `<link rel="canonical">` targets, normalized.
- `hreflang` — list of `{lang, href}` pairs from `<link rel="alternate">`.
- `robots` — raw comma-joined robots/x-robots-tag string (lowercased).
- `robots_directives` — structured parse (`noindex`, `nofollow`, `noarchive`,
  `nosnippet`, `noimageindex`, `notranslate`, `none`, `unavailable_after`,
  `max-snippet`, `max-image-preview`, `max-video-preview`). `none` expands
  to both `noindex` and `nofollow`, per Google's documented behavior.
- `language` — the `<html lang>` attribute.
- `viewport` — the `<meta name="viewport">` content.
- `pagination` — `{next, prev}` dictionary from `<link rel="next|prev">`.

**Content**

- `h1` / `headings` — list of H1 texts plus a full heading structure
  (`[{level, text}]`) across H1–H6.
- `body_text` — main-content text (first 100 000 characters). The extractor
  strips `script`, `style`, `noscript`, `nav`, `aside`, `footer`, and `form`
  nodes before measuring, and prefers `<main>` or `<article>` when present.
- `paragraphs` — up to 400 paragraph strings.
- `elements` — counts of `paragraphs`, `images`, `videos`, `lists`, `tables`
  inside the content root.
- `word_count` — split-on-whitespace token count of `body_text`.
- `text_html_ratio` — UTF-8 byte ratio of `body_text` over the raw HTML.

**Links and media**

- `links` — list of `Link(url, text, rel, target, nofollow)`.
- `empty_anchor_urls` — anchors whose visible text, `aria-label`, and image
  `alt` are all empty.
- `mixed_content_urls` — HTTP `src` attributes on an HTTPS page.
- `images_count` — raw `<img>` count.
- `images_without_alt` — `src` values of `<img>` nodes with no `alt` attribute.
- `image_details` — list of `Image(src, alt, title, width, height, loading)`.
  `alt=None` when the attribute is missing; `alt=""` when present but empty.

**Structured data**

- `structured_data` — JSON-LD summary from `extract_jsonld`, including script
  count, items, type counts, and syntax diagnostics (`jsonld_malformed`,
  `jsonld_oversized`, `jsonld_invalid_root`, `jsonld_missing_context`,
  `jsonld_missing_type`, `jsonld_unrecognized_context`).
- `microdata_types` — unique `itemtype` URIs declared on the page (no vocab
  fetch; capped at 50).

**Page-level metadata**

- `status` — HTTP status of the final response.
- `final_url` — URL after the last redirect.
- `content_type` — response `content-type`.
- `redirects` — count of hops before the final response.
- `redirect_chain` — `[{url, status, location?}]` for every hop, including the
  final one.
- `elapsed_ms` — wall-clock fetch time.
- `content_hash` — SHA-256 of the raw HTML body, suitable for change
  detection across runs.
- `inline_css_bytes` / `inline_js_bytes` — UTF-8 byte totals for inline
  `<style>` blocks and inline executable `<script>` blocks (external `src`
  scripts and non-executable types such as `application/ld+json` are
  excluded).

## Error handling

- `Page.error` carries the error label when a page cannot be fetched or
  parsed: `blocked_by_robots`, an exception class name, or a short message.
- Redirects that leave the start host are refused.
- Redirects into a robots-disallowed URL are refused (the destination is not
  fetched) and reported as `blocked_by_robots`.
- JSON-LD extraction never raises; syntax issues land in
  `structured_data["diagnostics"]`.

## Crawl telemetry

`Audit.stats` (`CrawlStats`) accumulates counters over a run:

- `requested`, `fetched`, `successful`, `failed`, `blocked_by_robots`
- `redirects`, `bytes_total`, `duration_ms`
- `status_counts` (status → count)
- `error_counts` (exception label → count)

`CrawlStats.summary()` produces a JSON-safe view including `avg_fetch_ms`.

Two structured log events are emitted on the `seo_fixer.crawler` logger:

- `crawl_start` with `start_url`, `max_pages`, `concurrency`, `render_js`.
- `crawl_done` with the full `stats.summary()` payload.
- `page_ok`, `page_error`, `page_blocked` at DEBUG/INFO for per-URL state.

Attach any handler or formatter you prefer; the records carry the event name
through `LogRecord.event` so a JSON formatter can key on it directly.

## Extension points

- **Transport.** Pass an `httpx.AsyncBaseTransport` to the `Crawler`
  constructor. The test suite uses `httpx.MockTransport` to drive the whole
  flow in process; the same seam works for a WSGI test transport or a
  caching transport in production.
- **Rendering.** Set `render_js=True` to use `Renderer` (Playwright). Install
  the `browser` extra and the Chromium runtime. The renderer vets every
  sub-request through `validate_target` so it inherits the SSRF guard.
- **Prioritization.** Pre-compute `priority_scores: {url: float}` and pass it
  on `CrawlConfig`. Higher scores run earlier within what has been
  discovered.
- **Detectors.** Rules live in `seo_fixer/detectors.py`. Each is a small
  function over a `Page` or `Audit`; new rules plug in without touching the
  crawler.

## Known limitations

- The crawler keeps a transient, in-memory URL queue. A persistent queue is
  out of scope for this module; wire one in by replacing the
  `asyncio.PriorityQueue` with a durable store and keep the enqueue/consumer
  contract.
- JavaScript rendering is optional and runs the main page only; it does not
  render sub-resources.
- `check_external` is a sampled link check, not a full external crawl. It is
  bounded by `external_limit` and ignores robots.
- The 2 MB response cap is a hard safety ceiling and is not configurable.
