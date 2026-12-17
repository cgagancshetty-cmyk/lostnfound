# SPARC Phase 3 — Architecture: photo-only reporting

| Module | Change |
|--------|--------|
| `findit/ai/attributes.py` (new) | attribute groups per category, `detect()`, `clip_colour()`, `outline_shape()`, `describe()` |
| `findit/ai/image_processing.py` | `suggest_categories(image_vector=...)` so the photo is embedded once; mask without centre fallback |
| `findit/reports/routes.py` | analysis adds attributes/colour/item name; lost route fills empty fields from the photo |
| `findit/forms.py` | `LostItemForm`: fields optional with a photo, required without |
| `templates/reports/report_lost.html`, `static/js/app.js` | photo-first lost form with AI box; in-browser shrinking |

No database change: attributes become part of the description text, which already feeds the matching engine.

ADR-14: shape from the outline, not CLIP (CLIP's tall/short guesses were wrong on real bottles).
ADR-15: colour from CLIP when ≥ 50 % sure, pixels otherwise (pixels were right on 1 of 10 real bottles).

**Gate 3: PASSED.**
