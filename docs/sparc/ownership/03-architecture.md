# SPARC Phase 3 — Architecture: proof of ownership

| Module | Responsibility |
|--------|----------------|
| `findit/ai/visual_details.py` (new) | detail groups, prompt building, `detect()`, claim parsing `check_claim()` — pure Python + NumPy, no Flask |
| `findit/ai/ocr.py` | `read_detailed()` also returns text boxes; `blur_regions()` |
| `findit/ai/image_processing.py` | `ImageEncoder.encode_texts()` (cached CLIP text vectors) |
| `findit/services/verification.py` (new) | visibility rule `can_see_found()`, attempts, auto-check, claims from search, smart search |
| `findit/services/matching_service.py` | stores visual details, OCR text, blurred copy when a report is prepared |
| `findit/matches/routes.py` | `/matches/search`, `/matches/search/found/<id>`, verification in the claim route |
| `findit/main/routes.py` | photo URL enforces the visibility rule and serves the blurred copy |

## Data model

- `found_items`: `finder_note` (private), `visual_details` (JSON), `blurred_filename`
- `ownership_checks` (new): `found_item_id` FK, `user_id` FK, **unique pair**, `attempts`, `verified`,
  `method` (`ai` / `lost-report` / `finder`), `matched` (JSON), timestamps

## Contracts

```python
visual_details.detect(image_vec, category, encode_texts) -> list[{"group", "label", "confidence"}]
visual_details.check_claim(text, details, ocr_text, finder_note) -> ClaimCheck(status, matched, contradictions)
verification.can_see_found(found, user) -> bool
verification.attempt(found, user, text, counts=True) -> ClaimCheck
```

## ADR-11: Group-wise zero-shot with a "nothing special" option

Comparing "keys with a Spider-Man keychain" against plain "keys" accepted almost every detail on real photos.
Competing options inside a group plus "nothing special" sentences made false characters disappear (max 0.24) while
real ones scored 0.62–0.96. Only results ≥ 0.6 are stored.

## ADR-12: Hide first, reveal after proof

Possible owners see category, place and date only. This makes copying impossible, at the cost that honest owners
can't glance at the photo first. The finder still decides, so an AI mistake never hands an item to the wrong person
and never permanently blocks the right one.

## ADR-13: Search on categories, not on hidden text

Search ranks *categories* by meaning, not the found descriptions, so the order of results cannot reveal details.

**Gate 3: PASSED** (constraints addressed, AI layer independent, blueprints still don't import each other).
