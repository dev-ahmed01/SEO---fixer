# SEO Fixer

An extensible, respectful website crawler and technical SEO auditor built in Python.

## Features

- Bounded same-host crawling, depth/page limits, request pacing, robots.txt support, and configurable user-agent.
- URL normalization, duplicate detection, redirects, structured HTML extraction, and optional JavaScript rendering with Playwright.
- 25+ on-page, site-wide, and link-quality checks with severity, evidence, and remediation guidance.
- JSON, CSV, and Markdown audit reports.
- Safe-by-default public-target validation, with explicit private-network opt-in for local testing.

## Quick start

Requires Python 3.11 or later.

~~~bash
python -m pip install -e ".[dev]"
seo-fixer crawl https://example.com --max-pages 100 --max-depth 3 --output reports/example
~~~

Optional browser rendering:

~~~bash
python -m pip install -e ".[browser]"
python -m playwright install chromium
seo-fixer crawl https://example.com --render-js
~~~

Optional external link validation (may generate additional requests):

~~~bash
seo-fixer crawl https://example.com --check-external --external-limit 50
~~~

Browse detectors: \`seo-fixer list-detectors\`. Run tests: \`pytest -q\`.

## Crawl settings

~~~text
seo-fixer crawl URL
  --max-pages 100        Maximum unique same-host URLs to visit
  --max-depth 3          Maximum link depth (start page is depth 0)
  --concurrency 3        Bounded workers
  --delay 1.0            Minimum seconds between same-host request starts
  --timeout 15           Request timeout in seconds
  --user-agent STRING    Identifiable crawler user-agent
  --render-js            Optional Playwright Chromium rendering
  --check-external       Check sampled outbound links for confirmed 404/410
  --external-limit 50    Maximum unique outbound URLs to check
  --detectors IDs        Comma-separated detector IDs
  --output PATH          Report output directory
  --allow-private        For explicitly trusted local development only
~~~

The crawler respects robots.txt. Disallowed pages are recorded but not fetched. Missing robots.txt allows crawling; unreachable or blocked robots.txt fails closed. Crawl-delay is a supported extension, not a universal standard. Same-host scope is intentional; use the final host as the seed URL for redirected www/non-www sites. User-selected crawl speed is a minimum and does not override stricter robots instructions.

**Security:** The default mode rejects loopback/private/link-local/reserved IP targets and checks redirect destinations. This is defense in depth, not a replacement for network egress firewalling or isolated workers. JavaScript rendering executes untrusted page scripts in a browser: deploy browser workers in a separate, restricted network namespace with no cloud metadata or internal network access. Only enable \`--allow-private\` for trusted local testing.

## Output

- \`summary.json\`: settings, page counts, detector counts, issues, and per-page observations.
- \`pages.csv\`: extracted SEO metadata and crawl response observations.
- \`issues.csv\`: findings with severity, URL, evidence, and recommended fix.
- \`report.md\`: grouped, human-readable audit with suggested next steps.

Title, description and word-count thresholds are heuristic quality indicators, not Google ranking requirements. A disallowed robots.txt URL is not equivalent to a noindex directive.

## Architecture

- \`seo_fixer/core.py\`: canonical URL handling, scope safety, HTML extraction, typed results.
- \`seo_fixer/robots.py\`: robots matching and crawl-delay parsing.
- \`seo_fixer/crawler.py\`: asynchronous fetching, scheduling, optional rendering and link checks.
- \`seo_fixer/detectors.py\`: independently selectable detectors.
- \`seo_fixer/report.py\`: export formats.
- \`seo_fixer/cli.py\`: configuration and CLI.

## Roadmap

1. **Phase 1 (this release):** bounded crawler, robust baseline detectors, CLI, JSON/CSV/Markdown exports and tests.
2. **Phase 2:** sitemap discovery, incremental crawl persistence, distributed scheduling, crawl history, retry queues and observability.
3. **Phase 3:** performance (Core Web Vitals via CrUX/PageSpeed), structured data, mobile rendering, richer international SEO, screenshots.
4. **Phase 4:** prioritization models trained on labeled issues, anomaly detection, searchable issue histories and change tracking.
5. **Phase 5:** hosted multi-tenant dashboard, permissions, scheduled crawling, cloud workers, notifications and third-party integrations.

Do not claim readiness for million-page crawling until persistent queues, deduplication storage, global rate controls, failure recovery and operational safeguards are implemented.

## References

- Robots exclusion standard: https://www.rfc-editor.org/rfc/rfc9309.html
- Google indexing controls: https://developers.google.com/search/docs/crawling-indexing/block-indexing
- Playwright Python: https://playwright.dev/python/docs/library
