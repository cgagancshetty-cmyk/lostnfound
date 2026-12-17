# SPARC Phase 5 — Completion

| AC | Code | Test | Status |
|----|------|------|--------|
| HO-1 | `lifecycle.respond_to_claim`, `new_handover_code` | test_accepting_a_claim… | ✅ |
| HO-2 | `matches/detail.html` (owner only), notification text | test_accepting_a_claim… | ✅ |
| HO-3 | `lifecycle.hand_over`, `matches.handover`, `admin.handover_desk` | test_finder_checks…, test_security_desk… | ✅ |
| HO-4 | `HANDOVER_MAX_ATTEMPTS`, `matches.new_code` | test_too_many_wrong_codes… | ✅ |
| HO-5 | `matches.complete` (unchanged) | test_owner_can_still_confirm… | ✅ |
| PS-1 | `PhotoSearchForm`, `matches/search.html` | test_photo_search_ranks… | ✅ |
| PS-2 | `verification.search_by_photo` | test_photo_search_ranks…, calibration | ✅ |
| PS-3 | `photo_label`, template shows no photo | both photo tests | ✅ |
| PS-4 | image opened from the upload stream, never saved | test_photo_search_ranks… | ✅ |
| PS-5 | same code path with handcrafted features | tests run without CLIP | ✅ |

Checklist: all 108 tests green · coverage 94 % · README (features, schema, algorithm, limitations, future work) and
`docs/VIVA_GUIDE.md` (2 questions, demo steps 4 and 8) updated · screenshots `16-handover-code-phone.png`,
`17-photo-search.png` · old databases get the 4 new `matches` columns automatically (`seed.ADDED_COLUMNS`).

**Gate 5: PASSED.**
