# SEO Fixer

An extensible, respectful website crawler and technical SEO auditor built in Python.

## Features

- Bounded same-host crawling, depth/page limits, request pacing, robots.txt support, and configurable user-agent.
- URL normalization, duplicate detection, redirects, structured HTML extraction, and optional JavaScript rendering with Playwright.
- 25+ on-page, site-wide, and link-quality checks with severity, evidence, and remediation guidance.
- JSON, CSV, and Markdown audit reports.
- Content analysis: sentence metrics, lexical variety, repeated paragraphs, heading structure, keyword targeting and explainable quality scores.
- Optional spaCy NER and sentence parsing with a separately installed language model; never claims to provide a trained quality predictor.
- Optional SERP competitor sampling via imported result URLs or legacy Google Custom Search JSON API (existing customers only).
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

## Phase 2: content quality and competitor comparisons

Basic content heuristics are enabled by default for any crawled HTML page. They do **not** require spaCy or a target keyword. Target keyword signals need an explicit assignment.

~~~bash
seo-fixer crawl https://example.com/ --keyword "coworking space" --output reports/coworking
seo-fixer crawl https://example.com/ --keyword-map examples/keyword-map.csv
~~~

Keyword CSV format (`url,keyword`) allows multiple rows per URL. Assign only intentional target keywords; the crawler does **not** infer rankings or search intent.

Optional statistical NLP with spaCy:

~~~bash
python -m pip install -e ".[nlp]"
python -m spacy download en_core_web_sm
seo-fixer crawl https://example.com/ --nlp spacy
~~~

The default `basic` analyzer uses deterministic tokenizer/sentence heuristics. The optional spaCy pipeline supplies model-based sentence and named-entity measurements when the named model is installed. A separate opt-in training command requires a labeled, licensed corpus and provides held-out evaluation. **Quality scores are auditable heuristics, not search-engine ranking scores.**

### Optional supervised content model

With a licensed, independently annotated dataset, SEO Fixer can train an experimental spaCy multi-label classifier. Input CSV columns:

`site,keyword,text,relevance,depth,uniqueness`

All labels are binary (0 or 1). The uniqueness label should rely on independent similarity evidence; it cannot be reliably determined from isolated prose. The training command requires at least 40 labeled examples from five independent sites, with both labels represented in training and held-out sites.

~~~bash
seo-fixer train-quality --corpus /secure/data/labeled-pages.csv --output models/quality-v1
seo-fixer crawl https://example.com/ --keyword "coworking space" --quality-model models/quality-v1
~~~

The trainer exports a model pipeline and `evaluation.json` with held-out precision, recall and F1. No training corpus or pretrained content quality model is bundled with this repository; predictions are experimental and reported separately from deterministic audit scores. Training data must be licensed and independently reviewed.

Compare competitor page content using an imported keyword/URL/rank sample:

~~~bash
seo-fixer crawl https://example.com/ \
  --keyword "coworking space" \
  --serp-file examples/serp-results.csv \
  --competitors-per-keyword 3 \
  --output reports/comparison
~~~

SERP CSV format: `keyword,url,rank`. Rank values are user-supplied and are not verified by SEO Fixer. Example URLs and ranks in the repository are placeholders, not actual search results. External competitor requests are opt-in, bounded, robots-aware, and subject to target safety validation. Comparison metrics include sampled word counts, H2 counts, and recurring topical terms missing from the audited page. The tool never assumes that using a missing word improves rankings.

**Important Google API update:** Google's Custom Search JSON API is closed to new customers and ends on **January 1, 2027** (https://developers.google.com/custom-search/v1/overview). Eligible existing customers may use the legacy adapter until the shutdown:

~~~bash
export GOOGLE_CSE_API_KEY="YOUR_EXISTING_API_KEY"
export GOOGLE_CSE_ID="YOUR_ENGINE_ID"
seo-fixer crawl https://example.com/ --keyword "coworking space" --legacy-google-serp
~~~

Do not commit API keys. For new projects, use the CSV import with results from an appropriately licensed SERP provider. Google Search Console queries are first-party site performance data, **not** competitor SERP rankings.

Browse detectors: `seo-fixer list-detectors`. Run tests: `pytest -q`.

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

**Security:** The default mode rejects loopback/private/link-local/reserved IP targets and checks redirect destinations. This is defense in depth, not a replacement for network egress firewalling or isolated workers. JavaScript rendering executes untrusted page scripts in a browser: deploy browser workers in a separate, restricted network namespace with no cloud metadata or internal network access. Only enable `--allow-private` for trusted local testing.

## Output

- `summary.json`: settings, page counts, detector counts, issues, and per-page observations.
- `pages.csv`: extracted SEO metadata and crawl response observations.
- `issues.csv`: findings with severity, URL, evidence, and recommended fix.
- `report.md`: grouped, human-readable audit with suggested next steps.
- `content.csv`: content metrics, heading counts, score dimensions, keywords and suggested improvements.
- `competitor_gaps.csv`: optional per-keyword competitor samples and potential missing topic terms.

Title, description and word-count thresholds are heuristic quality indicators, not Google ranking requirements. A disallowed robots.txt URL is not equivalent to a noindex directive.

## Architecture

- `seo_fixer/core.py`: canonical URL handling, scope safety, HTML extraction, typed results.
- `seo_fixer/robots.py`: robots matching and crawl-delay parsing.
- `seo_fixer/crawler.py`: asynchronous fetching, scheduling, optional rendering and link checks.
- `seo_fixer/detectors.py`: independently selectable detectors.
- `seo_fixer/report.py`: export formats.
- `seo_fixer/cli.py`: configuration and CLI.
- `seo_fixer/content.py`: NLP and transparent quality heuristics.
- `seo_fixer/competitors.py`: optional SERP imports, legacy Google adapter and robots-aware comparative crawling.

## Roadmap

1. **Phase 1 (this release):** bounded crawler, robust baseline detectors, CLI, JSON/CSV/Markdown exports and tests.
2. **Phase 2 (implemented):** content extraction, NLP metrics, heading/formatting audits, keyword targeting, explainable scoring, repeated-content proxy, and opt-in competitor comparisons. **Not included:** trained supervised SEO scoring or verified Google rankings.
3. **Phase 3:** persistent crawl state, sitemaps, and distributed scheduling; performance (Core Web Vitals via CrUX/PageSpeed), structured data, mobile rendering, richer international SEO, screenshots.
4. **Phase 4:** prioritization models trained on labeled issues, anomaly detection, searchable issue histories and change tracking.
5. **Phase 5:** hosted multi-tenant dashboard, permissions, scheduled crawling, cloud workers, notifications and third-party integrations.

Do not claim readiness for million-page crawling until persistent queues, deduplication storage, global rate controls, failure recovery and operational safeguards are implemented.

## References

- Robots exclusion standard: https://www.rfc-editor.org/rfc/rfc9309.html
- Google indexing controls: https://developers.google.com/search/docs/crawling-indexing/block-indexing
- Playwright Python: https://playwright.dev/python/docs/library
