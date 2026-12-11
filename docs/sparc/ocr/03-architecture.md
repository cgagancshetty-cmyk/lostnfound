# SPARC Phase 3 — Architecture: reading text on items (OCR)

## Modules

| Module | Change |
|--------|--------|
| `findit/ai/ocr.py` (new) | `TextReader` (lazy EasyOCR loader with fallback), `tokens`, `same_token`, `text_on_item_similarity`, `looks_like_id_card`. Imports only NumPy/Pillow and `image_processing`. |
| `findit/ai/matching_engine.py` | New component `ocr` ("Text on item") in `DEFAULT_WEIGHTS`; `ItemFeatures` gets `ocr_text` and `private_text`; one new reason in `explain()` |
| `findit/models.py` | `ocr_text` column on lost and found reports; `ocr_score` on matches |
| `findit/seed.py` | adds missing columns to an older database at start-up |
| `findit/services/matching_service.py` | reads the photo text when a report is saved; passes the owner's name and student ID as `private_text` (server-side only) |
| `findit/reports/routes.py` | photo analysis returns the text and the ID-card hint; deleting a photo clears its text |
| admin settings, dashboard, report pages | weight field, OCR status, private text shown to the reporter and admins only |

## Data contract

```python
@dataclass
class ItemFeatures:
    ...
    ocr_text: str = ""        # text read from this report's photo
    private_text: str = ""    # lost reports only: owner's name + student ID (never displayed)

ocr.text_on_item_similarity(found_text: str, owner_side_text: str, is_id_card: bool) -> Optional[float]
ocr.TextReader.read(path) -> Optional[str]      # None = not tried / failed, "" = nothing found
```

## ADR-8: EasyOCR for text reading

- **Options:** Tesseract (`pytesseract`), EasyOCR, a cloud OCR API.
- **Decision:** EasyOCR. It installs with `pip` alone on Windows (Tesseract needs a separate installer and PATH
  setup) and runs on PyTorch, which FindIT already uses. Its models are about 95 MB. A cloud API is excluded by the
  project rule that matching must run locally.
- **Trade-off:** adds OpenCV, scikit-image and torchvision as dependencies (≈ 150 MB) and 2–5 s per photo on a CPU.
  It is optional: without it the component is simply never available.

## ADR-9: OCR text is evidence, never display

The text on an ID card is personal data. It is stored on the report, used inside the matching engine and shown only
to the person who photographed it and to admins. Match reasons say "matches"/"does not match" without the words.
The photo itself is still shown to a possible owner (unchanged behaviour for all found items); OCR reduces that
exposure because a card with another person's name drops to low similarity, which students never see. Blurring
names on photos is listed as a future enhancement.

## ADR-10: Missing words are not evidence, except on ID cards

A brand on earphones that the owner did not mention says nothing, so no overlap → component left out. An ID card
exists to carry its owner's name, so a readable name that does not match is real evidence → 0.

## Dependency check

`findit/ai/ocr.py` → `image_processing` only. `matching_engine` → `ocr`. No new imports between blueprints; no cycles
(`tests/test_matching_engine.py::test_engine_module_has_no_flask_or_db_imports` covers the new module automatically).

## Gate 3 check
| Criterion | Result |
|-----------|--------|
| Constraints addressed | ✅ local + pip-only (ADR-8), privacy (ADR-9), AI layer independent |
| No circular imports | ✅ |

**Gate 3: PASSED.**
