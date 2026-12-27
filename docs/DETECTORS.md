# Detector engine and audit reporting

This document covers the modular issue-detection engine, how detectors are
configured and extended, and the structure of the audit report they feed.

## The detector catalog

Every finding carries a stable `code` (e.g. `missing_title`). Each code has a
**detector specification** that describes it for humans and for reporting:

| Field | Meaning |
| --- | --- |
| `code` | Stable identifier emitted on each `Issue`. |
| `severity` | `high`, `medium`, `low`, or `info`. |
| `description` | One-line, plain-language statement of what the detector flags. |
| `recommendation` | How to fix a finding. |
| `impact` | Estimated effect on search performance: `low`, `medium`, `high`. |
| `effort` | Work to resolve: `small`, `medium`, `investigate`, `review`. |
| `page_types` | Page kinds the detector applies to (`all`, `article`, `product`, …). |
| `source` | `builtin` or `custom`. |

Severity and the remediation text are owned by `detectors.RULES` (a single
source of truth). The enrichment fields (`description`, `impact`, `effort`,
`page_types`) live in `seo_fixer/detector_registry.py`. A code with no explicit
enrichment still resolves through severity-derived fallbacks, so the catalog is
always complete.

Get the full catalog in code:

```python
from seo_fixer.detectors import catalog
for spec in catalog():
    print(spec.code, spec.severity, spec.impact, spec.effort, spec.page_types)
```

Or from the CLI:

```bash
seo-fixer list-detectors
```

`impact` and `effort` are honest, coarse heuristics for prioritization. They are
**not** predictions of ranking change or traffic uplift.

## Enabling and disabling detectors

Pass a set of codes to run only those detectors; omit it to run all:

```python
from seo_fixer.detectors import detect
issues = detect(audit, enabled={"missing_title", "broken_internal_link"})
```

Unknown codes raise `ValueError`. Custom-detector codes (below) are accepted.
From the CLI, use `--detectors code1,code2`.

## Configurable thresholds

Threshold-driven detectors read their limits from a `DetectorConfig`. The
defaults reproduce the engine's historical behavior exactly.

| Option | Default | Controls |
| --- | --- | --- |
| `title_min_length` | 30 | `short_title` |
| `title_max_length` | 60 | `long_title` |
| `description_min_length` | 70 | `short_description` |
| `description_max_length` | 160 | `long_description` |
| `thin_content_min_words` | 150 | `thin_content` |
| `slow_response_ms` | 0 (off) | `slow_response` |

```python
from seo_fixer.detectors import detect
from seo_fixer.detector_registry import DetectorConfig

config = DetectorConfig(title_max_length=70, slow_response_ms=2000)
issues = detect(audit, config=config)
```

`slow_response` is opt-in: it stays dormant at the default `0`, so a default
audit is unchanged. Set a millisecond threshold to flag pages whose server
response time (`Page.elapsed_ms`) exceeds it.

CLI equivalents on `seo-fixer crawl`:
`--title-min`, `--title-max`, `--desc-min`, `--desc-max`,
`--thin-content-words`, `--slow-response-ms`.

## Writing a custom detector

A custom detector is a `DetectorSpec` plus a callable
`(audit, config) -> Iterable[Issue]`. Register it once at import time; `detect`
runs every registered custom detector after the built-ins and honors the
`enabled` filter for them too.

```python
from seo_fixer.core import Issue
from seo_fixer.detector_registry import DetectorSpec, register_detector

spec = DetectorSpec(
    code="custom:no_trailing_slash",
    severity="low",
    impact="low",
    effort="small",
    description="Flags internal URLs served without a trailing slash.",
    recommendation="Canonicalize to a single trailing-slash convention.",
    page_types=("all",),
)

def detector(audit, config):
    for page in audit.pages:
        if page.status == 200 and not page.url.rstrip().endswith("/"):
            yield Issue(spec.code, spec.severity, page.url,
                        "URL has no trailing slash.", spec.recommendation)

register_detector(spec, detector)
```

Rules the registry enforces:

- `severity` must be one of `high`/`medium`/`low`/`info`; `impact` one of
  `low`/`medium`/`high`.
- A custom `code` may not collide with a built-in code.
- Each emitted `Issue.code` must equal the spec's `code`.

Use `unregister_detector(code)` or `clear_custom_detectors()` to remove them
(the latter is handy in tests).

## Report structure

`report.export()` writes to the output directory:

- **`summary.json`** — machine-readable audit, including:
  - crawl counts (`total_pages`, `pages_fetched`, `blocked_by_robots`),
  - `issues_by_type`, `issues_by_severity`, `issues_by_impact`,
  - `top_issue_categories` — the executive summary: the most prevalent
    categories, each with `count`, `severity`, `impact` and `effort`,
  - per-page records and the full issue list,
  - `settings`, including the `detector_thresholds` used.
- **`issues.csv`** — one row per finding with columns
  `code, severity, impact, effort, url, message, recommendation, evidence`.
  Cells are formula-injection-safe for spreadsheet users.
- **`pages.csv`**, **`content.csv`**, **`competitor_gaps.csv`** — supporting data.
- **`report.md`** — human-readable summary: findings by severity, a
  **Top issue categories** table (count / severity / search impact / effort),
  then findings by type with each type's severity, search impact and effort.
- **`fix_proposals.json`** (via the CLI) — prioritized, review-only proposals.
  Each proposal carries `priority`, `impact`, `effort`, and
  `approval_required: true`. The engine never edits a site automatically.

### Comparison across runs

`seo_fixer/history.py` stores each run (and per-page metrics) in a local SQLite
database when `--history-db` is supplied. `anomalies.history_regressions`
compares the current crawl against the last stored run for the same URL and
flags `historical_regression` findings (HTTP regressions, content-score drops,
body-text shrinkage).

## Extending reporting

`impact_for(code, severity)` and `effort_for(code, severity)` in
`detector_registry` are the shared source of the impact/effort values used by
the report and the fix proposals, so a change there propagates everywhere.
Query `summary.json` or `issues.csv` directly for custom report formats.
