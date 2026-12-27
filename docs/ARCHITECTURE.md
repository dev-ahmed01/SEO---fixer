# seo_fixer package architecture

The `seo_fixer` library is organised into layered subpackages. Dependencies run in
one direction only: a layer may import from itself and from the layers below it,
never from a layer above. This keeps the crawl/diagnose core free of any dependency
on reporting, research, or the evaluation harness, and makes each layer testable on
its own.

```
                         cli  (entry point: wires everything together)
                          │
   ┌──────────────────────┼───────────────────────────┐
quality                research                     (apps/service)
 (catalog, evaluation,  (learning, anomalies,
  corpus)                intent, rank_study,
   │                     training, competitors)
   │                        │
 detect ───────────┐     reporting
 (detectors,       │     (report, recommendations,
  advanced)        │      history, dashboard)
   │               │        │
 analyze ──────────┘        │
 (content, links,           │
  performance, mobile)      │
   │          crawl         │
   │          (crawler,     │
   │           log_analysis)│
   └──────────┬─────────────┘
          foundation
   (core, structured_data, robots)
```

## Layers

| Layer | Modules | May depend on |
|-------|---------|---------------|
| `foundation` | `core`, `structured_data`, `robots` | — (self only) |
| `crawl` | `crawler`, `log_analysis` | foundation |
| `analyze` | `content`, `links`, `performance`, `mobile` | foundation |
| `detect` | `detectors`, `advanced` | foundation, analyze |
| `reporting` | `report`, `recommendations`, `history`, `dashboard` | foundation |
| `research` | `learning`, `anomalies`, `intent`, `rank_study`, `training`, `competitors` | foundation, analyze, crawl, reporting |
| `quality` | `catalog`, `evaluation`, `corpus` | foundation, analyze, detect |

`cli` sits above every layer and is allowed to import from all of them.

`foundation.core` and `foundation.structured_data` have a deliberate mutual
dependency (extraction needs JSON-LD parsing; issue types are shared), kept inside
the layer and broken at import time with a function-local import in `core`.

The dependency direction is enforced by `tests/test_architecture.py`, which fails if
any module imports a layer it is not allowed to.

## Backward compatibility

Every module keeps its original import path. The old flat paths — `seo_fixer.core`,
`seo_fixer.detectors`, `seo_fixer.catalog`, and so on — are thin shim modules that
re-export from the layer path, so existing imports (and the test suite, which still
imports the flat paths) keep working unchanged. New code should import from the layer
path, e.g. `from seo_fixer.foundation.core import extract_html`.
