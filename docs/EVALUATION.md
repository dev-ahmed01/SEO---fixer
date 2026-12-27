# Detector accuracy evaluation harness

This harness measures how well SEO Fixer's **offline** technical-SEO detectors agree
with hand-authored ground truth, and guards that agreement against regressions. It is
the measurement backbone for the "diagnose issues with high accuracy" and
"self-improving" goals: it turns detector quality into numbers (precision, recall, F1
per detector) that a change can be checked against.

## What it is — and what it is not

- **It is** a deterministic, offline evaluation over a synthetic corpus of ~100
  labeled "sites". Each page is parsed with the same `extract_html` the crawler uses,
  assembled into an `Audit`, and run through the real detector functions
  (`detect`, `structured_data_issues`, `graph_issues`). No network, PageSpeed,
  browser, or history is involved, so results are reproducible in CI.
- **It is not** a measurement on the live web. The corpus is authored by hand; its
  ground-truth labels encode detector *intent* (the documented thresholds and
  remediation in `seo_fixer/detectors.py`), not observed output. It exercises detector
  logic across controlled scenarios but cannot represent the full variety of real
  pages, and the headline numbers should be read as "agreement with intent on the
  corpus", not "accuracy on the internet".

Because the labels come from intent rather than from the current code, agreement is a
real signal: during development this harness surfaced genuine false positives (for
example, a status-code scenario that linked every page to a 404, and a stuffed-keyword
page whose paragraph length straddled the `long_paragraphs` threshold). Those were
fixed in the corpus; a detector that drifts from intent will show up the same way.

## Scope: which detectors are scored

Only detectors whose output is fully determined by crawled page content can be scored
offline. The harness partitions every rule in `RULES` into:

- **Evaluable** (`seo_fixer.evaluation.EVALUABLE`) — on-page, site-wide, content,
  keyword, JSON-LD, status/redirect and internal-link-graph detectors. These are
  scored.
- **Live-only** (`seo_fixer.evaluation.LIVE_ONLY`) — PageSpeed/Lighthouse, Playwright
  mobile parity, Isolation-Forest/history anomalies, external-link checks and
  competitor sampling. These require live services or data the harness does not
  provide, so they are **reported as not evaluated**, never silently assumed correct.

Two evaluable heuristic composites (`low_content_score`, `low_text_html_ratio`) have
no positive ground-truth example because their exact firing is impractical to assert
by hand; they are still probed negatively by the clean-page fixtures.

## Scoring model

The matchable unit is `(detector_code, url)` presence. For each page and each
evaluable code (excluding the page's `ignore` set):

- **TP** — labeled expected and the detector fired.
- **FN** — labeled expected and the detector was silent.
- **FP** — not expected and the detector fired.
- True negatives are not counted.

`clean=True` pages expect nothing and assert the whole evaluable set negative, making
them strong false-positive probes. Metrics are reported micro (over all cells),
macro (mean over active codes), and per detector, plus per-site precision/recall/F1
and explicit false-positive / false-negative lists.

## Running it

```bash
pip install -e ".[dev]"

# Score the corpus, write reports/evaluation/evaluation.{json,md}
seo-fixer evaluate --sites 100

# Compare against the committed baseline and fail on regression (used in CI)
seo-fixer evaluate --sites 100 --baseline eval/baseline.json --check

# After an intentional, reviewed detector change, refresh the baseline
seo-fixer evaluate --sites 100 --baseline eval/baseline.json --update-baseline
```

The committed baseline lives at `eval/baseline.json`; a readable snapshot is at
`eval/evaluation.md`. CI runs the `--check` form on every push and pull request across
Python 3.11–3.13, so any detector change that lowers precision/recall/F1 beyond
`--tolerance` (default 0), drops a detector, or introduces a new false-positive code
fails the build.

## Extending the corpus

Add or edit scenario templates in `seo_fixer/corpus.py`. Each template returns a
`GroundTruthSite` of `GroundTruthPage`s; a page supplies either `html` (parsed via
`extract_html`) or a pre-built `Page` (for status/redirect/error/robots cases), and
labels the evaluable codes it `expected`s. Keep labels deterministic across clones —
avoid content whose word or paragraph counts straddle a threshold. Then refresh the
baseline with `--update-baseline` and review the diff. `tests/test_evaluation.py`
checks that every label is evaluable, that the corpus is deterministic, and that the
committed baseline still holds.

## Relationship to the broader product spec

This harness implements the *measurement and regression* core of the auditing tool's
accuracy goals (precision/recall/F1 per detector, a tuning-ready false-positive /
false-negative breakdown, and a CI guard). It deliberately does **not** attempt a
live crawl of 100 real third-party sites, manual human ground-truth labeling, a 95%+
accuracy claim on the live web, or production deployment — those require authorized
targets, human annotators, and infrastructure outside this repository. The synthetic
corpus is an honest, reproducible substitute that makes detector accuracy a tracked,
testable number today, and a place to add the real labeled cases as they become
available.
