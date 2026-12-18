# SPARC Phase 4 — Refinement: photo-only reporting

| AC | Test |
|----|------|
| PH-1, PH-4 | `test_model_paths.py::test_lost_report_with_only_a_photo`, `test_zero_effort_found_report_uses_ai_category` |
| PH-2, PH-3 | `test_model_paths.py::test_attribute_detection_and_wording` |
| PH-5 | `test_lost_report_with_only_a_photo` (no photo → errors) and the existing lost-report tests |
| PH-6 | browser check below |
| PH-7 | AI box text, README |

Real models, real photos (19 bottle photos from public Hugging Face datasets, 120 lost-and-found photos):

| Finding | Change |
|---------|--------|
| attributes below 60 % were often wrong (fitness band vs smartwatch) | threshold 0.5 → 0.6 |
| CLIP called tall bottles "short and wide" | shape from the outline instead: right on every clean outline |
| clear plastic bottles were called glass | glass removed from the options |
| pixel colour said grey for a black bottle, silver for white ones | CLIP colour when ≥ 50 % sure |
| black JBL headphones (student's photo, floral background) shown as grey: CLIP said black at 44 %, below 50 % | CLIP may choose between neutral colours at ≥ 35 % and 2× its second answer; checked on 141 real photos: 3 changed, all correct |
| a blank photo got a shape from the centre fallback | outline without centre fallback |
| "with a screw cap, tall and slim" read badly | shape before "with …" phrases |

Browser (Playwright, real models): a 9.3 MB, 4000 × 4000 bottle photo on Report Lost was shrunk in the browser,
then filled in Water Bottle · black · "Black stainless steel water bottle, tall and slim, with a screw cap." Submitted
with only the location: report saved, alert live, no console or server errors.

Full suite: 101 passed.

**Gate 4: PASSED.**
