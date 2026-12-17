# SPARC Phase 4 — Refinement

## Tests (`tests/test_handover.py`, 7 tests)

| AC | Test |
|----|------|
| HO-1, HO-2 | `test_accepting_a_claim_creates_a_code_only_the_owner_sees` (code on the owner's page only, never in a notification, owner cannot submit their own code) |
| HO-3 | `test_finder_checks_the_code_before_handing_over` (wrong code, bad format, right code → recovered, who/when recorded, code cleared) · `test_security_desk_checks_the_code` |
| HO-4 | `test_too_many_wrong_codes_lock_until_owner_makes_a_new_one` |
| HO-5 | `test_owner_can_still_confirm_recovery_and_old_matches_get_a_code` |
| PS-1–PS-4 | `test_photo_search_ranks_similar_items_first_without_showing_photos` (ranking, no photo or name in the page, upload folder unchanged, text narrows categories) |
| PS-3, PS-5 | `test_photo_search_service_labels_and_bad_files` (labels, item without photo last, non-image refused; runs on the fallback image features) |

Full suite: **108 passed**, coverage **94 %**.

## Checked with the real models

* Calibration on 129 real photos (120 lost-and-found photos + 9 bottles), each "re-taken" by cropping 10–25 %,
  tilting ±15° on a new background and changing brightness/colour: rescaled similarity to its own original had a
  median of 0.76 (95 % ≥ 0.40, 64 % ≥ 0.70); against other items a median of 0.00 (3.5 % ≥ 0.40, 0.5 % ≥ 0.70).
  The true item ranked 1st in 81 % and in the top 3 in 95 % of searches across all 129. The 0.40 / 0.70 labels were
  kept.
* Browser run (Playwright, real CLIP): finder accepted Sneha's claim → she saw code 6148 on her phone → a wrong code
  was refused with "4 attempts left" → the right code closed the case ("Handover code checked by the finder"). Photo
  search with a re-cropped photo of the plain car keys listed the keys first ("Looks very similar"), no found photos on
  the page, nothing new in the upload folder, no console or server errors.

## Review fixes

* **CLIP category guess hid the right item.** The first browser search filtered by CLIP's guess "Electronic
  Accessory" for the car keys and showed nothing. Removed the filter (ADR-18).
* A scripted template edit replaced an empty slice and multiplied the file; restored from git and rewritten by hand.
* The handover flash messages live in `services/lifecycle.py` so the match page and the admin desk share them
  (blueprints never import each other).

**Gate 4: PASSED.**
