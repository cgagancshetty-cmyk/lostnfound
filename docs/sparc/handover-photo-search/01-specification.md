# SPARC Phase 1 — Specification: safe handover code + search by photo

## Safe handover code

| ID | Acceptance criterion |
|----|----------------------|
| HO-1 | When the finder accepts a claim, a random 4-digit code is created for that match |
| HO-2 | Only the owner (and admins) can see the code, on the match page; it is never in notifications or e-mails |
| HO-3 | The finder or an admin (security desk) enters the code; a correct code marks the item as handed over and recovered, recording who handed it over and when |
| HO-4 | A wrong code is refused; after 5 wrong codes the code is locked and the owner can create a new one |
| HO-5 | The owner can still confirm "I received my item" themselves |

## Search by photo

| ID | Acceptance criterion |
|----|----------------------|
| PS-1 | On Search, a student can add a photo of their item (with or without text) |
| PS-2 | Open found items with photos are ranked by how similar they look (same image model as matching) |
| PS-3 | Results still show only category, place, date and a coarse "looks very similar / similar" label, never the photo; the claim still needs the hidden-details check |
| PS-4 | The search photo is not stored |
| PS-5 | Works with the fallback image features when CLIP is not loaded |

Constraints: no new model or dependency; every new state-changing route is POST + CSRF + role check.

Edge cases: code entered by the owner themselves (refused: the finder/desk checks it); claim accepted before this
feature (no code yet → created when the page is opened); found items without photos (listed after, without a label);
photo search with a text query (categories from the text, ranking from the photo); a photo of an item CLIP
cannot name (it must still be found: no category filter from the photo).

**Gate 1: PASSED** (10 ACs, constraints and edge cases).
