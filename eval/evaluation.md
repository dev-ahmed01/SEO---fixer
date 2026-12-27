# Detector accuracy evaluation

- Sites: **100** · Pages: **477**
- Evaluable detectors: **59** (live-only, not evaluated: 15)

## Headline metrics

| Aggregate | Precision | Recall | F1 | TP | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| Micro | 1.000 | 1.000 | 1.000 | 469 | 0 | 0 |
| Macro (57 active codes) | 1.000 | 1.000 | 1.000 | | | |

## Per-detector

| Detector | Support | Precision | Recall | F1 | FP | FN |
| --- | --- | --- | --- | --- | --- | --- |
| `broken_internal_link` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `deep_redirect_chain` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `duplicate_description` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `duplicate_title` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `empty_anchor` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `excessive_pagination` | 22 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `external_canonical` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `fetch_failed` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `heading_level_jump` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `hreflang_invalid_code` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `hreflang_missing_href` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `hreflang_missing_x_default` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `hreflang_no_return_tag` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `http_error` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `identical_body` | 24 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `images_missing_alt` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_invalid_root` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_malformed` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_missing_context` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_missing_type` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_oversized` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `jsonld_unrecognized_context` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_absent_body` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_missing_h1` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_missing_title` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `keyword_stuffing` | 10 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `long_description` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `long_paragraphs` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `long_title` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `meta_refresh_redirect` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_canonical` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_description` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_h1` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_html_lang` | 4 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_title` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `missing_viewport` | 4 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `mixed_content` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `multiple_canonicals` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `multiple_h1` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `multiple_viewport` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `nofollow` | 4 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `noindex` | 4 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `nonself_canonical` | 14 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `pagination_depth` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `redirected` | 11 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `render_failed` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `repeated_boilerplate` | 24 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `robots_blocked` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `short_description` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `short_title` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `soft_404` | 5 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `sparse_subheadings` | 7 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `target_keyword_overlap` | 20 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `thin_content` | 12 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `trailing_slash_inconsistency` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `unexpected_status` | 8 | 1.000 | 1.000 | 1.000 | 0 | 0 |
| `unlinked_in_sample` | 3 | 1.000 | 1.000 | 1.000 | 0 | 0 |

## Evaluable detectors with no positive ground-truth example
_(still probed negatively by clean pages)_

`low_content_score`, `low_text_html_ratio`

## Not evaluated (require live services or history)

`broken_external_link`, `competitor_topic_gap`, `field_vital_needs_review`, `historical_regression`, `low_lab_performance`, `mobile_check_unavailable`, `mobile_content_parity`, `mobile_horizontal_overflow`, `mobile_http_error`, `mobile_redirect_mismatch`, `page_metric_outlier`, `pagespeed_unavailable`, `small_mobile_text`, `small_touch_targets`, `unsupported_mobile_media`

> Synthetic corpus; ground truth authored from detector intent. A controlled substitute for a manually labeled crawl, not a live-web result.
