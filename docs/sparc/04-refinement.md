# SPARC Phase 4 — Refinement

Implementation was refined against the specification with tests, a browser run of the whole app and review fixes.

## 4.1 Issues found and fixed during refinement

| # | Found by | Problem | Fix |
|---|----------|---------|-----|
| R1 | Gate 3 review | Blueprints imported helpers from other blueprints (`community → reports`, `matches → main`) | Moved to `services/queries.py`; downward-only imports |
| R2 | Demo scores | Handcrafted image features were dominated by the photo background (earbuds vs umbrella 0.69 ≈ earbuds vs earbuds 0.70) | Background estimated from border pixels and excluded from the colour histogram; rescale range recalibrated (0.50–0.90) |
| R3 | `test_dominant_colour_detection` | Thin objects (bottle) detected as the background colour ("white") | Same foreground mask used for colour detection; removed deprecated `Image.getdata` |
| R4 | Manual check | Dark grey calculator detected as "brown" | Several reference shades per colour name (light/dark grey, blue, green) |
| R5 | `test_report_found_with_photo_only_minimum_fields` | Auto description "Black other." and item name "Other" when no category is known | "item" / "Found item" used for category `other` |
| R6 | Playwright mobile check | Horizontal overflow at phone width (`min-w-0` is not a Bootstrap 5 class) | Added CSS so flex rows shrink and truncate |
| R7 | Screenshot review | Admin charts far too tall | Fixed-height chart containers, `maintainAspectRatio: false` |
| R8 | Offline requirement | Bootstrap/Chart.js loaded from a CDN | Vendored into `findit/static/vendor/` (≈0.9 MB) |
| R9 | Forward-compatibility | WTForms 3.4 will drop tuple `SelectField` choices | `WTForms<3.4` pinned in `requirements.txt` |

## 4.2 Test results

```
python -m pytest --cov=findit
70 passed, 1 skipped
TOTAL coverage 93%
```

The skipped test runs the real Sentence-Transformer and is skipped when the model cannot be downloaded (the build
environment had no access to huggingface.co). The real-model code path is covered by fake encoders that implement
the same interface (`FakeSemanticEncoder`, `FakeClip`), and every loader failure is tested to fall back gracefully.

## 4.3 Browser verification (Playwright, headless Chromium)

As student, finder and admin: every page returned HTTP 200 with no console or JavaScript errors. The flow was
exercised end-to-end: upload a photo on the found form, the AI pre-fills colour and description, submit, the
owner sends a claim, the finder accepts and sends a message. A privacy check confirmed the finder never sees the
owner's name or e-mail. All student pages were also checked at iPhone 13 width with no horizontal overflow.

## Gate 4 check
| Criterion | Result |
|-----------|--------|
| All ACs have passing tests | ✅ see traceability matrix in `05-completion.md` |
| Review approved | ✅ issues R1–R9 fixed |
| Coverage ≥ 80 % | ✅ 93 % |

**Gate 4: PASSED** → advance to Completion.
