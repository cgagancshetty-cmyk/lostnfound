# SPARC Phase 1 — Specification: reading text on items (OCR)

Feature: read the text printed or written on an item (the name and roll number on an ID card, a name written in
a notebook, a brand on earphones) and use it, privately, as extra evidence when matching.

## Problem

CLIP recognises *what kind* of item a photo shows, but it cannot read. Two ID cards from the same college look
almost identical, so photo similarity cannot tell Rahul's card from Priya's. The name and roll number on the card
can.

## Acceptance criteria

- **OCR-1** When a lost or found report has a photo, the text on it is read locally (EasyOCR, no cloud API) and
  stored with the report.
- **OCR-2** The text read from a photo is private: only the person who reported it and admins can see it. It never
  appears in community alerts, match pages, notifications or to the other student.
- **OCR-3** Matching gets a new component, **"Text on item"**. It compares the words read from the *found* photo with
  the owner's side: for ID cards only the owner's account name, student ID and private details; for other items the
  whole lost report as well. Single-character OCR mistakes in names and roll numbers are tolerated.
- **OCR-4** For ordinary items, any matching word scores 1 and no matching word leaves the component out (a brand
  the owner did not mention is not evidence against). For **ID cards** the score is the share of matching words
  (name + surname + roll number = full); if 2+ words were read and none matches, it scores 0.
- **OCR-5** Words printed on every card (college, student, identity, valid, …), colours and common words never count
  as a match. Roll numbers must match exactly (after correcting look-alike characters such as S/5 and O/0), so a
  classmate's number one digit away does not match.
- **OCR-6** The component's weight is admin-configurable (default 35, the same as the description, relative to the
  other weights) and is
  re-normalised like every other component. The match reason says *whether* the text matched, never *which* words.
- **OCR-7** On the found-item form, if the photo's text looks like an ID card (e.g. "student", "identity", "roll"),
  the category is suggested as ID Card even when CLIP is unsure.
- **OCR-8** If EasyOCR is not installed, cannot load its model, or is turned off (`FINDIT_OCR=none`), everything else
  works as before; the admin dashboard shows the OCR status.
- **OCR-9** Removing a report's photo also removes the text read from it.

## Constraints

- Runs on a normal Windows laptop with `pip` only (EasyOCR is pure pip; Tesseract would need a separate installer).
- `findit/ai/ocr.py` must not import Flask, SQLAlchemy or the models (same rule as the rest of `findit/ai/`).
- No face recognition and no reading of text for public display.
- Reading one photo should take a few seconds at most on a CPU (photos are downscaled first).

## Edge cases

| Case | Expected |
|------|----------|
| Photo has no text | Component left out |
| Blurry photo, OCR returns nonsense | No overlap → left out (or 0 for ID cards); other components still decide |
| OCR reads `23C5045` for `23CS045` | Still matches (look-alike correction) |
| Classmate's roll number `23CS046` | Does not match |
| Same college name on every card | Ignored (generic words) |
| Owner has no student ID in their profile | Name and description words are still used |
| Very long text (a book page) | Stored up to 500 characters |
| OCR crashes on a corrupted image | Logged; report saved without OCR text |

## Gate 1 check
| Criterion | Result |
|-----------|--------|
| ≥ 3 acceptance criteria with IDs | ✅ 9 (OCR-1 … OCR-9) |
| Constraints listed | ✅ |
| Edge cases listed | ✅ 8 |

**Gate 1: PASSED.**
