# SPARC Phase 1 — Specification: photo-only reporting

Goal: a student can report a lost (or found) item with just a photo, a place and a time. The AI works out what it
looks like; the description is optional.

| ID | Acceptance criterion |
|----|----------------------|
| PH-1 | Uploading a photo on Report Lost fills in category, colour, item name and description, as on Report Found |
| PH-2 | The description includes attributes seen on the photo: material, type, lid/strap/frame and (bottles) shape |
| PH-3 | Only confident attributes are used; unsure ones are left out |
| PH-4 | Description, category, name and colour are optional when there is a photo; the server fills in what is empty; the student's own words always win |
| PH-5 | Without a photo, category, name and a ≥ 10-character description are required |
| PH-6 | Photos larger than the upload limit (phone photos) still work |
| PH-7 | Size is not guessed; the student is told why |

Constraints: no new model, no new dependency; `findit/ai/` stays free of Flask/DB imports; works with models off.

Edge cases: photo the AI can't classify (ask for the category); student picks a different category than the AI
(don't reuse the AI's attributes); plain photo with nothing standing out (no shape); browser can't shrink the file
(upload the original).

**Gate 1: PASSED** (7 ACs, constraints and edge cases listed).
