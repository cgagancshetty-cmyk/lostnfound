# SPARC Phase 3 — Architecture

| Module | Change |
|--------|--------|
| `models.py` / `seed.py` | `matches.handover_code`, `handover_attempts`, `handed_over_at`, `handed_over_by_id` (added to old databases automatically) |
| `services/lifecycle.py` | create the code on accept; `hand_over()`, `new_handover_code()` |
| `matches/routes.py` | `POST /matches/<id>/handover`, `POST /matches/<id>/new-code`; search accepts a photo (POST) |
| `services/verification.py` | `rank_by_photo()` |
| templates | code box for the owner, code entry for finder/admin, photo field on Search |

ADR-16: 4 digits are enough because the code only has to stop the wrong *person at the desk* (who gets 5 tries),
not an online attacker; it is compared with `hmac.compare_digest`.
ADR-17: photo-search results show a coarse label, not the score or the photo, so the ownership check stays meaningful.
ADR-18: CLIP's category guess is not used to filter photo-search results. In the browser test it called a car key
an "electronic accessory" (above the 40 % threshold) and the keys disappeared from the results. Ranking all open items
by similarity already puts the same kind first; typed words still narrow the categories.

**Gate 3: PASSED.**
