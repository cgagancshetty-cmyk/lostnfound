# SPARC Phase 4 — Refinement: proof of ownership

## Code

| File | Change |
|------|--------|
| `findit/ai/visual_details.py` (new) | detail groups, zero-shot `detect()`, aliases, `check_claim()` |
| `findit/ai/ocr.py` | `read_detailed()` returns text boxes; `blur_regions()` |
| `findit/ai/image_processing.py` | `encode_texts()` with a prompt cache |
| `findit/services/verification.py` (new) | visibility rule, attempts and limits, auto-check, search claims, smart search |
| `findit/services/matching_service.py` | stores hidden details and the blurred copy; `score_pair()` for search claims |
| `findit/matches/routes.py` | claim verification, `/matches/search`, `/matches/search/found/<id>` |
| `findit/main/routes.py` | photo URL: original / blurred copy / 404 |
| `findit/reports/routes.py` | finder note, remove a wrong detail, cleanup on photo delete |
| `findit/models.py`, `findit/seed.py` | `OwnershipCheck` table, 4 new columns (added automatically to old databases) |
| templates | locked found card, "Prove it's yours", verification result for the finder, search pages, hidden-details panel |

## Tests (`tests/test_verification.py`, 15 tests)

| AC | Test |
|----|------|
| OWN-1 | `test_detect_keeps_only_confident_details`, `test_finder_corrects_hidden_details` |
| OWN-2 | `test_owner_cannot_see_photo_until_details_are_described`, `test_smart_search_hides_details_and_needs_proof` |
| OWN-3 | `test_correct_detail_verifies_in_any_spelling`, `test_text_on_item_and_finder_note`, `test_correct_description_unlocks_photo_and_tells_finder` |
| OWN-4 | `test_wrong_detail_or_guessing_is_rejected`, `test_details_in_public_alerts_are_no_secret` |
| OWN-5 | `test_owner_cannot_see_photo_until_details_are_described`, `test_daily_limit_and_search_categories` |
| OWN-6 | `test_nothing_secret_cannot_be_checked`, `test_item_without_secrets_goes_to_finder` |
| OWN-7 | `test_lost_report_details_verify_automatically` |
| OWN-8 | `test_smart_search_hides_details_and_needs_proof`, `test_daily_limit_and_search_categories` |
| OWN-9 | `test_blur_changes_only_the_text_area`, `test_text_on_photo_is_blurred_for_owner` |
| OWN-10 | whole suite runs with models disabled; `test_model_paths.py` fake CLIP gives no details |

Full suite: **99 passed**, coverage **94 %** (`visual_details.py` 97 %, `verification.py` 95 %).

## Check with the real models

Real CLIP + EasyOCR + MiniLM, real car-key photo from a public lost-and-found dataset:

| Case | Result |
|------|--------|
| keys + Spider-Man figure | category keys; hidden details Spider-Man (95 %), red tag (66 %) |
| same keys, no figure | Audi logo (67 %), orange tag (84 %) — both really on the photo |
| printed ID card "PRIYA NAIR 23CS112" | read by OCR, blurred copy saved, Priya auto-verified from her lost report, 91 % match |
| search "car keys" / "airpods" / "purse" / "specs" / "college id" | keys / earphones / wallet / spectacles / ID card |
| "batman keychain" | refused, 2 attempts left, photo 404 |
| "car key with a small Spiderman figure on the ring" | verified, photo 200 |

Browser run (Playwright): search, prove-it page, finder's hidden-details panel, verified match, blurred ID card: no
console errors, no server errors.

## Review fixes

| Problem found | Fix |
|---------------|-----|
| With the figure pasted on, CLIP called the tag "red" instead of orange: a real owner saying "orange tag" was refused | tag colour is weak: never verifies alone, never contradicts |
| a fraudster could copy a detail from the owner's public community alert | details mentioned in other students' active alerts don't count |
| trying the right character after a wrong one would eventually succeed | one guess per kind of detail (`burned_groups`) |
| low-similarity pairs created by search claims were hidden from both students | shown once they are no longer just "suggested" |
| older found reports had no hidden details | detected lazily the next time they are matched |

**Gate 4: PASSED** (every AC has a passing test, coverage ≥ 80 %).
