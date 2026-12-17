# SPARC Phase 2 — Pseudocode

```
accept claim -> match.handover_code = 4 random digits (secrets), attempts = 0

enter_code(match, user, code):          # user = finder or admin
    if match.status != accepted: refuse
    if attempts >= 5: refuse ("ask the owner for a new code")
    if code == match.handover_code (constant-time compare):
        match.handed_over_at = now; handed_over_by = user
        mark lost + found recovered, match completed; notify owner and finder
    else: attempts += 1; log

new_code(match, owner): only when locked -> new code, attempts = 0

photo search(photo, text):
    vec = image encoder(photo)                      # temp file, deleted afterwards
    categories = from the typed words if any, else all (CLIP's guess is NOT a filter, see ADR-18)
    for open found item in categories (not the searcher's) with an embedding from the same model:
        sim = rescale(cosine(vec, item vector))
    sort by sim; label >= 0.7 "looks very similar", >= 0.4 "looks similar", else no label
```

Error paths: unreadable photo → message, text search still works; no image model → fallback features.
Complexity: O(n) cosines per search over cached vectors.

**Gate 2: PASSED.**
