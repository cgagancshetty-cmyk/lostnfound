# SPARC Phase 5 — Completion: reading text on items (OCR)

## Traceability matrix

| AC | Implementation | Test(s) in `tests/test_ocr.py` |
|----|----------------|--------------------------------|
| OCR-1 read text locally and store it | `ocr.TextReader`, `matching_service._refresh_ocr_text`, `FoundItem/LostItem.ocr_text` | `test_id_card_flow_text_is_used_privately`, `test_real_easyocr_reads_an_id_card` |
| OCR-2 text private | templates show it only on the reporter's and admin's pages; reasons never quote it | `test_id_card_flow_text_is_used_privately`, `test_engine_ranks_the_right_owner_first_and_hides_the_words` |
| OCR-3 "Text on item" component | `matching_engine.text_on_item_score`, `ocr.text_on_item_similarity` | `test_text_on_item_similarity_rules`, `test_engine_ranks_the_right_owner_first_and_hides_the_words` |
| OCR-4 no evidence vs evidence against | `ocr.text_on_item_similarity` | `test_text_on_item_similarity_rules`, `test_missing_text_leaves_component_out` |
| OCR-5 generic words, exact codes | `ocr.distinctive`, `ocr.same_token` | `test_same_token_tolerates_ocr_mistakes_but_not_other_roll_numbers`, `test_generic_card_words_and_colours_never_count` |
| OCR-6 configurable weight, re-normalised | `DEFAULT_WEIGHTS["ocr"]`, `SettingsForm.w_ocr` | `test_admin_sees_ocr_status_and_weight`, `test_workflows.py::test_admin_users_locations_settings` |
| OCR-7 ID-card hint | `reports.routes._add_text_reading`, `ocr.looks_like_id_card` | `test_analyze_image_suggests_id_card_from_text` |
| OCR-8 graceful fallback + status | `TextReader._load`, `model_status()`, admin dashboard | `test_reader_disabled_or_missing`, `test_admin_sees_ocr_status_and_weight` |
| OCR-9 delete photo deletes text | `reports.routes.delete_photo` | `test_id_card_flow_text_is_used_privately` |

## Documentation updated

README (features, architecture, stack, schema, algorithm section with the OCR rules, model trade-offs,
`FINDIT_OCR`, measured results, tests, limitations, future work), `docs/VIVA_GUIDE.md` (how OCR scoring works,
questions, demo step), `sample_data/sample_reports.json` + `scripts/demo_matching.py` (ID-card example: lost #4 vs
found #105/#106), `requirements.txt` (`easyocr`).

## Checklist

- [x] All tests green (84 passed), coverage 94 %
- [x] Real EasyOCR verified on rotated, blurred card photos; browser flow verified
- [x] Works without EasyOCR (`FINDIT_OCR=none` or not installed)
- [x] Older databases upgraded automatically
- [ ] Try with photos of real cards on the student's laptop (`flask download-models` now also fetches EasyOCR)

## Gate 5 check
| Criterion | Result |
|-----------|--------|
| All tests green | ✅ |
| README updated | ✅ |

**Gate 5: PASSED.**
