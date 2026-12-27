# Detector accuracy evaluation

- Sites: **100** · Pages: **492**
- Evaluable detectors: **52** (live-only, not evaluated: 15)

## Headline metrics

| Aggregate | Precision | Recall | F1 | TP | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Micro | 1.000 | 1.000 | 1.000 | 510 | 0 | 0 |
| Macro (50 active codes) | 1.000 | 1.000 | 1.000 | | | |

## Per-detector

| Detector | Support | Precision | Recall | F1 | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| `broken_internal_link` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `deep_redirect_chain` | 4 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `duplicate_description` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `duplicate_title` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `empty_anchor` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `excessive_pagination` | 22 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `external_canonical` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `fetch_failed` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `heading_level_jump` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `hreflang_missing_href` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `http_error` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `identical_body` | 28 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `images_missing_alt` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_invalid_root` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_malformed` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_missing_context` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_missing_type` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_oversized` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_unrecognized_context` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_absent_body` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_missing_h1` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_missing_title` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_stuffing` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `long_description` | 9 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `long_paragraphs` | 14 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `long_title` | 9 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_canonical` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_description` | 9 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_h1` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_html_lang` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_title` | 9 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_viewport` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `mixed_content` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `multiple_canonicals` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `multiple_h1` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `nofollow` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `noindex` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `nonself_canonical` | 16 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `pagination_depth` | 4 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `redirected` | 16 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `render_failed` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `repeated_boilerplate` | 28 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `robots_blocked` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `short_description` | 9 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `short_title` | 9 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `sparse_subheadings` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `target_keyword_overlap` | 20 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `thin_content` | 14 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `unexpected_status` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `unlinked_in_sample` | 4 | 1.000 | 1.000 | 1.000 | 0 | 0 |

## Evaluable detectors with no positive ground-truth example
_(still probed negatively by clean pages)_

`low_content_score`, `low_text_html_ratio`

## Not evaluated (require live services or history)

`broken_external_link`, `competitor_topic_gap`, `field_vital_needs_review`, `historical_regression`, `low_lab_performance`, `mobile_check_unavailable`, `mobile_content_parity`, `mobile_horizontal_overflow`, `mobile_http_error`, `mobile_redirect_mismatch`, `page_metric_outlier`, `pagespeed_unavailable`, `small_mobile_text`, `small_touch_targets`, `unsupported_mobile_media`

> Synthetic corpus; ground truth authored from detector intent. A controlled substitute for a manually labeled crawl, not a live-web result.
