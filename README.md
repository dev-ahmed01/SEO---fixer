# SEO Fixer

An extensible, respectful website crawler and technical SEO auditor built in Python.

## Features

- Bounded same-host crawling, depth/page limits, request pacing, robots.txt support, and configurable user-agent.
- URL normalization, duplicate detection, redirects, structured HTML extraction, and optional JavaScript rendering with Playwright.
- 40+ on-page, site-wide, graph, and link-quality checks with severity, evidence, and remediation guidance.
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

## Phase 3: links, Lighthouse, mobile and trends

Site-map and internal link-flow reports are generated by every crawl:

~~~bash
seo-fixer crawl https://example.com/ --max-pages 100 --output reports/site-a
# Open reports/site-a/graph.html in a browser (loads D3 from a CDN).
~~~

`graph.json` includes crawled internal links, in/out degree, redirect hops, page sections, pagination-like paths, and a PageRank-style internal flow proxy. **Only URLs found in the bounded crawl are known.** A page with no observed inbound links is merely "unlinked within the sample," not necessarily a true orphan. This internal link-flow proxy is not Google's PageRank.

Optional PageSpeed Insights v5 (samples up to 25 pages, mobile or desktop):

~~~bash
export PAGESPEED_API_KEY="YOUR_KEY"
seo-fixer crawl https://example.com/ --pagespeed --pagespeed-limit 5 \
  --pagespeed-strategy both --output reports/performance
~~~

Performance exports distinguish Lighthouse **lab** scores from CrUX URL-level/origin-level **field** metrics. Modern Core Web Vitals are **LCP, INP and CLS** (FID was replaced in March 2024). CLS field percentiles are converted from PSI's integer scale. No value is invented when field data is unavailable, and some PageSpeed API integrations may no longer return CrUX field data in the future.

Optional mobile/desktop parity requires Playwright Chromium:

~~~bash
python -m pip install -e ".[browser]"
python -m playwright install chromium
seo-fixer crawl https://example.com/ --mobile-check --mobile-limit 3 \
  --output reports/mobile
~~~

Browser checks compare page status, redirects, visible primary text, horizontal overflow, small interactive targets and small text at a phone-sized viewport. `mobile_score` is a transparent heuristic penalty score, **not** Google's retired Mobile-Friendly Test. The Google test and its API were retired in December 2023. Browser execution of arbitrary website JavaScript requires network isolation in production.

For crawl history and a local dashboard:

~~~bash
python -m pip install -e ".[dashboard]"
seo-fixer crawl https://example.com/ --output reports/run1 --history-db reports/audits.sqlite
seo-fixer crawl https://example.com/ --output reports/run2 --history-db reports/audits.sqlite
seo-fixer dashboard --reports-dir reports --history-db reports/audits.sqlite
~~~

The Streamlit frontend is **local and read-only**: issue search/filters, page sections, link-flow table, performance/mobile tables, multirun trendlines and interactive D3 graph. It is not a secured multi-user hosting service. Restrict network access if exposing it outside localhost. Crawl history stores numeric metrics; complete JSON exports remain per run.

Additional files: `graph.json`, `graph.html`, `performance.json`, `performance.csv`, `mobile.json`, `mobile.csv`, `fix_proposals.json`, `anomalies.json`.

## Phase 4: experimental ML and issue triage

Install only the dependencies you need:

~~~bash
python -m pip install -e ".[ml]"
# Transformer intent training (much larger, requires locally provisioned weights)
python -m pip install -e ".[transformers]"
~~~

**Future traffic prediction.** Train only on data whose feature window occurs BEFORE the target period. CSV columns: `site,url,future_organic_sessions,url_depth,incoming_links,link_flow,word_count,content_score,lab_score,mobile_parity,gsc_impressions_previous,ga_sessions_previous`. Requires >=60 examples across >=6 independent sites, with grouped site holdout and baseline comparison. Training labels need real future organic sessions; historical sessions and impressions are optional previous-period features.

~~~bash
seo-fixer train-importance --csv /secure/data/traffic-training.csv --output models/traffic-v1
seo-fixer score-importance --report reports/run1/summary.json \
  --model models/traffic-v1 --output reports/priorities.csv
seo-fixer crawl https://example.com/ --priority-file reports/priorities.csv
~~~

The priority file affects order among **already discovered** URLs only; unknown URLs still require normal link discovery. Data is **not** claimed to forecast Google positions.

**Anomaly detection** uses Isolation Forest (when >=20 pages have content measurements) plus rule-based content regressions against previous history:

~~~bash
seo-fixer crawl https://example.com/ --ml-anomalies \
  --history-db reports/audits.sqlite --output reports/anomaly-run
~~~

Outliers are investigation flags, not automatically actionable issues.

**Keyword intent classifier.** CSV columns: `site,keyword,intent`, with one of `informational,navigational,commercial,transactional`. Supply at least 60 independently labeled examples across six sites. Provide an already downloaded, trusted local BERT-compatible checkpoint; this CLI does **not** automatically download a language model.

~~~bash
seo-fixer train-intent --csv /secure/data/intent.csv \
  --base-model /secure/models/distilbert-base-uncased --output models/intent-v1
seo-fixer crawl https://example.com/ --keyword "best coworking" \
  --intent-model models/intent-v1
~~~

Holdout results are included in `evaluation.json`. No actual pretrained weights or labeled intent corpus ship with SEO Fixer, so the models cannot produce useful real predictions until trained and externally validated.

**Ranking study.** For *licensed, provided* SERP observations, use CSV columns `keyword,rank,referring_domains,word_count,lcp_ms,cls,link_flow,content_score`:

~~~bash
seo-fixer ranking-study --csv /secure/data/ranks.csv \
  --output reports/rank-associations.json
~~~

This computes Spearman associations and a holdout-keyword LightGBM model with baseline MAE. **The output cannot identify causal ranking factors or quantify how many positions a fix will gain.** It does not scrape Google or make ranking guarantees.

**Contextual fixes.** `fix_proposals.json` ranks findings by severity, sampled link-flow and optional *previous-period* traffic (`--traffic-file`, CSV columns `url,previous_sessions`). Every proposed fix requires approval. SEO Fixer does not push one-click changes into arbitrary websites or CMS systems; production changes would need verified access and a reviewed patch workflow.

### Security and limitations

- PageSpeed and browser comparisons are explicit opt-ins, use bounded samples, and may make third-party requests. Use only with permission to test the target.
- Avoid `--allow-private` except trusted local test fixtures. DNS validation alone does not eliminate DNS rebinding; production crawlers require restrictive network egress controls.
- ML results are dataset-specific experiments. Compare held-out performance to a baseline; do not use low-quality models for real business decisions.
- No persistent distributed frontier, scalable million-URL scheduler, login/roles or production deployment is included.
- Google PSI documentation: https://developers.google.com/speed/docs/insights/v5/get-started
- Mobile indexing: https://developers.google.com/search/docs/crawling-indexing/mobile/mobile-sites-mobile-first-indexing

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

The package is organised into layered subpackages with a one-way dependency
direction (lower layers never import higher ones). See
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full diagram and the rules;
`tests/test_architecture.py` enforces them.

- `seo_fixer/foundation/` — `core` (canonical URL handling, scope safety, HTML
  extraction, typed results), `structured_data` (JSON-LD), `robots` (matching and
  crawl-delay parsing). Depends on nothing else.
- `seo_fixer/crawl/` — `crawler` (asynchronous fetching, scheduling, optional
  rendering and link checks), `log_analysis`.
- `seo_fixer/analyze/` — `content` (NLP and transparent quality heuristics), `links`
  (graph centrality, link issues, offline-optional D3 site map), `performance`
  (bounded PSI v5/Lighthouse lab and CrUX field extraction), `mobile` (Playwright
  two-viewport parity and heuristics).
- `seo_fixer/detect/` — `detectors` (independently selectable detectors), `advanced`.
- `seo_fixer/reporting/` — `report` (export formats), `recommendations` (review-only
  issue prioritization), `history` (per-site metrics history in SQLite), `dashboard`
  (local Streamlit audit browser).
- `seo_fixer/research/` — `learning` (opt-in LightGBM model and prior-crawl URL
  priority), `anomalies` (optional Isolation Forest and regression flags), `intent`
  (optional local Transformer keyword-intent fine-tuning), `rank_study` (offline
  noncausal ranking associations), `training`, `competitors` (optional SERP imports
  and robots-aware comparative crawling).
- `seo_fixer/quality/` — `catalog` (canonical issue catalog), `evaluation` (offline
  detector precision/recall/F1 scoring and regression guard), `corpus` (deterministic
  synthetic ground-truth corpus).
- `seo_fixer/cli.py`: configuration and CLI (wires all layers together).

Every module keeps its original flat import path (`seo_fixer.core`,
`seo_fixer.detectors`, …) via thin back-compat shims, so existing imports continue to
work; new code should import from the layer path.

## Research-led v0.6 increment

The documented goal is a broad SEO platform; this milestone adds three concrete building blocks while preserving the HTTPX + Playwright crawler and React/FastAPI architecture.

- **JSON-LD technical auditing:** bounded JSON-LD extraction, types, parse errors and conservative warnings. It is not Google's Rich Results Test and does not promise eligibility.
- **Historical GSC reporting:** tenant-isolated date/page/query observations, weighted average position, clicks and impressions, 90-day chart in the React Search performance section; bounded and manual syncs require an authorised existing GSC integration. Coverage is a partial Search Console top-row sample, not live SERP tracking.
- **Access-log analysis:** local Apache/Nginx combined and JSONL (plain/gzip) CLI with error URL counts, crawler-like request summaries and bounded crawl overlap. Raw IPs, referrers, user agents and URL query values are not saved. Googlebot labels are unverified.

Commands:

    seo-fixer crawl https://example.com --max-pages 100 --output reports/site
    seo-fixer analyze-logs --site-url https://example.com --log-file /private/access.log.gz --crawl-summary reports/site/summary.json --output reports/logs

The SaaS database adds an Alembic revision named 0002_gsc for Search Console history. Run migration before restarting a deployed API.

See [research-informed product blueprint](docs/PRODUCT_BLUEPRINT.md) for the 10-feature status matrix, milestone gates, evaluation rules, and architecture priorities.

## Phase 5 — SaaS beta foundation

This repository now has a **multi-tenant FastAPI service**, React/OIDC portal, PostgreSQL-backed job queue and scheduler, AWS S3/GCP GCS artifact storage, signed outgoing webhooks, API-key/RBAC management, read-only WordPress, Shopify, GA4 and GSC adapters, DNS site verification, and optional private ML inference. SaaS components are **pre-production** and do not imply cloud deployment or regulatory/security certification.

- Deployment and cloud setup: [Deployment runbook](docs/DEPLOYMENT.md)
- Local containers: Dockerfile.api, Dockerfile.ml, web/Dockerfile and compose.yaml
- AWS EKS/GCP GKE: k8s/base and overlays
- API reference: FastAPI /docs and /openapi.json after starting the service
- API tests: install with Python optional extras service and dev; run pytest
- Frontend: cd web; npm install; npm run build
- XML sitemaps: --sitemap-mode generic or --sitemap-mode wordpress (disabled by default)

The **proposed** one-click CMS content updates are **not automatically applied**. Any production CMS write path needs explicit approval, revision checks and rollback. OAuth installation/token refresh and stronger egress controls remain work for general availability.

## Technical SEO issue catalog

A single, machine-readable registry of every technical-SEO issue the tool knows about,
organized into categories, classified **major** or **minor**, and indexed for fast
parser lookup (`seo_fixer/catalog.py`). It is the source of truth the detectors
implement against, and it records coverage honestly: each issue is either
**implemented** (a live detector emits it) or **planned** (a recognized problem not yet
detected). The major/minor class is derived from severity (`high`/`medium` → major,
`low`/`info` → minor) and stored on every entry.

~~~bash
seo-fixer catalog                                   # table of all issues
seo-fixer catalog --impact major --status planned   # filter by facet
seo-fixer catalog --category security --format json # parser-friendly JSON
seo-fixer catalog --format json --output docs/issue-catalog.json
~~~

Programmatic lookup uses the prebuilt indexes `BY_ID`, `BY_CATEGORY`, `BY_IMPACT`,
`BY_STATUS`, `BY_SEVERITY`, `catalog.get(id)` and `catalog.filter_entries(...)`;
`catalog.to_dict()` emits the whole catalog plus indexes. Committed artifacts:
[docs/issue-catalog.json](docs/issue-catalog.json) (machine-readable) and
[docs/ISSUE_CATALOG.md](docs/ISSUE_CATALOG.md) (readable). A test keeps the catalog in
lockstep with the live detectors and fails if the committed JSON goes stale. Severity
and impact are advisory heuristics, not ranking requirements.

## Detector accuracy evaluation

A deterministic, offline harness scores the technical-SEO detectors against a
hand-labeled synthetic corpus of ~100 "sites" and guards accuracy against regressions
in CI. It reports precision, recall and F1 per detector, with explicit false-positive
and false-negative breakdowns, and clearly separates detectors it can score offline
from live-only ones (PageSpeed, Playwright mobile, anomalies, external/competitor
checks) that it reports as **not evaluated** rather than assuming correct.

~~~bash
seo-fixer evaluate --sites 100                                  # write reports/evaluation/*
seo-fixer evaluate --sites 100 --baseline eval/baseline.json --check   # CI regression guard
seo-fixer evaluate --sites 100 --baseline eval/baseline.json --update-baseline
~~~

Ground truth encodes detector **intent** (documented thresholds and remediation), not
current output, so agreement is a real signal and drift shows up as a measured drop.
The corpus is a reproducible substitute for a manually labeled crawl of real sites,
**not** a live-web accuracy result. Committed baseline: `eval/baseline.json`; readable
snapshot: `eval/evaluation.md`. See [evaluation harness](docs/EVALUATION.md).

## Roadmap and verification

1. **Phase 1 (implemented):** respectful bounded crawler and base audit reports.
2. **Phase 2 (implemented):** explainable content metrics, keyword targeting and optional competitor samples.
3. **Phase 3 (implemented as local modules):** sampled link graph and D3 visualization, PageSpeed v5 API adapter, mobile browser heuristics, SQLite crawl history and local Streamlit dashboard.
4. **Phase 4 (experimental tools):** optional LightGBM prediction/training, local Transformer intent training, anomaly diagnostics, non-causal rank associations, and human-reviewed fix proposals.
5. **Phase 5 (beta foundation):** cloud deployment templates, multi-tenant API and portal, read-only CMS/analytics adapters, scheduler, signed webhooks and issue feedback. **Further production work:** distributed scheduler, real-world performance/mobile integration testing, licensed labeled training data, external validation, authentication/permissions, secure worker isolation and deployment.

Do not claim readiness for million-page crawling until persistent queues, deduplication storage, global rate controls, failure recovery and operational safeguards are implemented.

## References

- Robots exclusion standard: https://www.rfc-editor.org/rfc/rfc9309.html
- Google indexing controls: https://developers.google.com/search/docs/crawling-indexing/block-indexing
- Playwright Python: https://playwright.dev/python/docs/library
