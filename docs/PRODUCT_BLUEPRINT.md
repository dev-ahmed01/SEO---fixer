# SEO Fixer: Research-informed Product Blueprint

This blueprint extends the existing production-minded v0.6 beta codebase. It does NOT claim that all ten envisioned capabilities are production-ready.

## Core product

An explainable SEO auditing platform for technical SEOs, agencies and developers: detect root causes, show affected URLs, prioritize reviewable fixes, measure observed search performance, and avoid ranking guarantees.

## Capability matrix

| Area | Working foundation | Next major milestone |
| --- | --- | --- |
| Crawling | Bounded async Python HTTPX crawl, robots controls, Playwright opt-in, sitemap discovery, PostgreSQL jobs | Distributed persistent crawl frontier and cross-worker host politeness for millions of URLs |
| On-page SEO | Metadata, canonical, link, content and structured-data rule identifiers | Template-aware diagnostics and human-validated false-positive rates |
| Content quality | Explainable content heuristics, spaCy, optional trained intent model | Real evaluation datasets, expert quality rubrics, multilingual support |
| Technical SEO | Core Web Vitals, mobile parity, link graph, JSON-LD syntax, sitemaps | Rich result type-specific checks, hreflang reciprocity, adaptive HTTP caching |
| Backlinks | Outbound links only, no inbound backlink provider index | Licensed backlink API, referring-domain profiles, human-reviewed outreach |
| Search performance | GSC page/query/date records and average position history | Refresh-token OAuth, scheduled syncs, licensed geo/device SERP position feed |
| Server logs | Local Apache/Nginx and JSONL analyser, aggregate-only exports | Secure tenant-scoped log ingestion, verified crawler IP identity, trend comparisons |
| Recommendations | Evidence, severity, priority proxies and review-only fix proposals | Task lifecycle, editorial approvals, CMS draft preview and rollback |
| Reporting | React portal, charts, crawl history, Streamlit local tool | Section-level cohorts, better filtering, stakeholder exports and cost reporting |
| Automation | Scheduled jobs, signed webhooks, anomaly flags, experimental ML | Tenant quotas, adaptive recrawling, performance feedback and distributed queue |

The requested stack mentions Scrapy, Puppeteer, TensorFlow and Elasticsearch. The repository already uses HTTPX, Playwright, spaCy/scikit-learn/LightGBM, Postgres and React. Preserve these functioning components and introduce alternatives only after benchmarks or feature requirements justify migration. For example, search indexing may become useful beyond a few million stored issue records, but should complement transactional Postgres, not replace tenant authorization.

## Research constraints

Google Search Console Search Analytics returns top rows and does not guarantee exhaustive query data. It reports average position, NOT real-time geo/device-specific rank. Store historical samples and label them as such:
https://developers.google.com/webmaster-tools/v1/searchanalytics/query

Google structured data must meet both technical and content policies. Syntactically valid JSON-LD does not guarantee rich result appearance. The current checker is syntax-oriented, not a clone of Google's Rich Results Test:
https://developers.google.com/search/docs/appearance/structured-data/intro-structured-data

Robots.txt controls access to crawling, not guaranteed exclusion from indexing. A noindex directive on a robots-blocked page may not be seen:
https://developers.google.com/search/docs/crawling-indexing/robots/intro

Bot names in logs are spoofable. Verified Googlebot identification requires reverse/forward DNS or Google's crawler IP lists. Current log reports deliberately say claimed_googlebot, not verified:
https://developers.google.com/crawling/docs/crawlers-fetchers/verify-google-requests

Google's crawl-budget recommendations apply most to high-URL-volume, frequently changing sites. Prioritize per-domain politeness and inventory quality before brute-force concurrency:
https://developers.google.com/crawling/docs/crawl-budget

## Stage gates

### Gate 1: Useful technical beta
Onboarding, verified site, structured-data checks, crawl logs locally, GSC history, export and issue review. Complete once deterministic CI passes and five distinct representative site types are reviewed by humans for false positives.

### Gate 2: Secure customer beta
Managed OAuth/consent/refresh, encrypted tokens with rotation, external SSRF-safe egress gateway, tenant quotas, backup/restore, disaster recovery, customer data export and deletion, and penetration tests. No public SaaS launch before this gate.

### Gate 3: Search intelligence
Scheduled incremental GSC snapshots, approved backlink provider, licensed SERP data with location/device dimensions, stable issue tracking, human feedback datasets and crawl/log/GSC correlation. Report data gaps explicitly.

### Gate 4: Scaling
Durable frontier with crawl partitions, cluster-wide politeness, robots cache, managed queues, lease renewal, crash replay, hosted indexing as justified by benchmarks, and reproducible 1,000/100,000/1,000,000-page load tests.

### Gate 5: Assisted CMS fixes
Safe suggested drafts, explicit customer approval, version checks, preview, audit trail, rollback and post-fix verification. No unattended live-site mutations or automatic disavow submissions.

## Data quality and ML contracts

- Training features must predate prediction labels; test on future periods and holdout sites.
- Do not present uncalibrated content metrics as Google's ranking signals.
- Google Search Console average position is impression-weighted. Position shifts alone do not establish a causal fix effect.
- Self-selected reviewer feedback is useful triage, not an unbiased measure of accuracy.
- Never train automatically on customer data without data rights, consent and human review.
- Never generate authoritative traffic/revenue predictions without validated error bounds.

## Current CLI and API

Technical crawl:

    seo-fixer crawl https://example.com/ --max-pages 100 --output reports/site

Privacy-preserving access-log analysis:

    seo-fixer analyze-logs --log-file /private/access.log.gz --site-url https://example.com/ --crawl-summary reports/site/summary.json --output reports/logs

After a GSC connection is installed for a verified site, an authorized user can call the following endpoints:

    POST /v1/organizations/{org_id}/sites/{site_id}/search-performance/sync?days=14
    GET /v1/organizations/{org_id}/sites/{site_id}/search-performance?days=90

Web portal section Search performance shows historical clicks, impressions, average position and top query samples.

## Product success measurements

Engineering: audited pages per hour, robots compliance, p95 job delay, retry recovery, cloud cost per 1,000 pages, multi-tenant incident count, and accuracy on independently labelled issue fixtures.

Customer: first verified audit completion, recommendations acted on, issues genuinely fixed after rescans, repeated monthly usage, search clicks and impressions observed over time, site/customer retention, and revenue attributed by credible measurement designs rather than simplistic before/after claims.

Deployment remains a separate step: passing CI does not provision AWS/GCP, establish a paid data provider, or complete security clearance.
