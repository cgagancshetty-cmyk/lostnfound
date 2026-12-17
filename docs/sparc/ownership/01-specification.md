# SPARC Phase 1 — Specification: proof of ownership, smart search, blurred text

## Problem

Anyone could file a fake lost report (or later, search) and see the photo of a found item, then describe it back in
a claim. The finder cannot tell a real owner from someone who copied what they saw. ID-card photos also show a
student's name to whoever is matched.

## Idea

Found items keep **hidden details** that the app reads from the photo and never shows to possible owners: things
like a Spider-Man keychain, a BMW logo, an orange tag, or text written on the item. To see the photo, a person must
describe those details themselves. Reuses the models FindIT already has (CLIP, EasyOCR); no new model is added.

## Acceptance criteria

- **OWN-1** When a found report with a photo is saved, the app detects hidden details with CLIP (a cartoon/superhero
  character, a brand logo, a tag or lanyard colour) and stores them privately with the text read by OCR. The finder may
  add a private note ("Anything only the owner would know?").
- **OWN-2** Until ownership is proven, a possible owner sees only the category, where and when it was found. Photo,
  item name, description, colour, brand and hidden details are hidden, also from the photo URL itself.
- **OWN-3** The claimant describes the item in their own words. Verified only if at least one hidden detail is
  described correctly (a detected character/logo/tag colour, a word written on the item, or a word from the finder's
  note) **and** nothing contradicts it (naming a different character, logo or tag colour).
- **OWN-4** Listing many options to guess ("Spider-Man or Batman or Groot") counts as a contradiction.
- **OWN-5** At most 3 attempts per item and 10 failed attempts per student per day. Failures are logged for admins.
  Failure messages never reveal which details exist.
- **OWN-6** If verified, the photo is unlocked and the claim is sent to the finder marked "details verified". If the
  item has no hidden details, or attempts run out, the description goes to the finder unverified and the finder
  decides. The finder always makes the final handover decision.
- **OWN-7** A lost report written *before* the match (its description and private details) is checked once
  automatically, so honest owners who described their item well are verified without typing again.
- **OWN-8** Smart search: a student types what they lost ("airpods", "purse", "car key"); FindIT understands the
  meaning, picks the matching categories and lists open found items showing only category, place and date. Search
  never uses hidden details, so results cannot leak them.
- **OWN-9** Text on found photos (names, roll numbers) is blurred for everyone except the finder and admins, using
  the OCR text positions.
- **OWN-10** Everything works without the AI models: no CLIP → no visual details (OCR text and finder note still
  work); no OCR → no blur and no text details.

## Constraints

- No new AI model and no cloud API. Keyword rules where possible.
- Detection must be *conservative*: a false detail would lock out the real owner, so only confident results are kept.
- `findit/ai/` stays independent of Flask and the database.

## Edge cases

| Case | Expected |
|------|----------|
| Plain keys, nothing distinctive, no note | Cannot be checked → description goes to the finder |
| Owner says "Spiderman", "spider-man" or "spider man" | All recognised |
| Owner says "black key with an orange tag" (black is not a tag colour) | Not a contradiction |
| Fraudster lists every colour | Contradiction → not verified |
| CLIP mistakes one character for another | Owner not verified → after attempts, finder decides |
| Finder searches for their own item | Not listed |
| Photo deleted | Hidden details and blurred copy deleted |

## Gate 1 check
| Criterion | Result |
|-----------|--------|
| ≥ 3 ACs with IDs | ✅ 10 (OWN-1 … OWN-10) |
| Constraints and edge cases listed | ✅ |

**Gate 1: PASSED.**
