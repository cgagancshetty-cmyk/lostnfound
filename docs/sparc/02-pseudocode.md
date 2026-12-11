# SPARC Phase 2 — Pseudocode

Covers the matching engine and the report/claim workflows. `n` = number of open reports of the other type,
`d` = embedding size (384 for MiniLM, 512 for CLIP).

## 2.1 Report submission (LOST-3, FOUND-4, MATCH-9, MATCH-10)

```
on submit(report):
    validate form on the server                      # error path → re-render form with messages (HTTP 400)
    filename ← save_image(photo) or None             # error path → UploadError message
    if report is FOUND and photo:
        suggestions ← analyse_photo(photo)           # category, colour, description
        fill only the fields the user left empty
    save report
    report.search_text ← build_search_text(name, category, colour, brand, description, private_marks)
    report.text_vec   ← text_encoder.encode(search_text)   if semantic model loaded   # O(d)
    report.image_vec  ← image_encoder.embed(photo)          if photo                   # O(d)
    if LOST and alert opted in: create anonymous alert
    check_duplicates(report)                         # same-type comparison, O(n·d)
    run_matching(report)                             # O(n·d)
```

## 2.2 run_matching(report)  — O(n·d)

```
if report.status not in {ACTIVE, POTENTIAL_MATCH}: return []
candidates ← open reports of the opposite type WHERE user ≠ report.user       # MATCH-10
results ← engine.match(features(report), [features(c) for c in candidates])
for r in results:
    row ← Match where (lost_id, found_id) = (r.lost, r.found)                 # unique constraint, MATCH-9
    if row is None and r.score < store_threshold: continue
    previous_level ← row.level or None
    upsert row with score, level, components, reasons
    if row active and r.level ∈ {high, possible}:
        mark both reports POTENTIAL_MATCH if ACTIVE
        if r.level ≠ previous_level and previous_level ≠ high:                # NOTIF-2
            notify owner (+ finder if high)                                   # NOTIF-1
commit
```

## 2.3 engine.score_pair(lost, found) — O(d)

```
c.text     ← rescale(cos(text_vec_l, text_vec_f))     (TF-IDF cosine if no model)
c.image    ← rescale(cos(img_l, img_f))  if both photos AND same embedding model else None
c.colour   ← 1 same | 0.7 same family | 0.3 multicolour | 0 else | None if missing
c.category ← 1 same | 0.5 related | 0 else | None if missing or "other"
c.location ← 1 same | max(0, 1 − dist/max_dist), ≥0.5 if same zone | None if missing
c.time     ← 0 if found < lost − 24h ; 1 if ≤ 2 days ; linear → 0 at window_days

available ← {k : c.k ≠ None and weight_k > 0}
if available empty: score ← 0
else: score ← 100 · Σ_{k∈available} w_k·c.k / Σ_{k∈available} w_k                    # MATCH-6
level ← high if score ≥ high_t else possible if score ≥ possible_t else low     # MATCH-7
reasons ← explain(c)                                                             # MATCH-8
```

`rescale(x) = clamp((x − floor) / (ceiling − floor), 0, 1)` with per-backend floor/ceiling because raw cosines of
unrelated items are not 0 (e.g. ~0.1–0.2 for MiniLM, ~0.5 for CLIP). This is a readability heuristic, not a
probability calibration.

## 2.4 Model loading (MATCH-11)

```
lazy on first use (thread-safe, once):
    if models disabled: backend ← fallback
    try: model ← SentenceTransformer(name, device="cpu")
    except any error: log warning; store error text; backend ← fallback
```

## 2.5 Category suggestion (FOUND-2) — CLIP zero-shot, O(P·d), P = 26 prompts

```
img ← embed(photo)
sims ← [cos(img, embed_text("a photo of " + prompt)) for prompt]
probs ← softmax(100 · sims)
category_conf ← Σ probs of the prompts mapped to that category
return top-3 categories (+ best prompt for the generated description)
```

## 2.6 Claim workflow (NOTIF-4) — state machine

```
SUGGESTED --owner claim(proof)--> CLAIM_REQUESTED --finder accept--> ACCEPTED --owner confirm--> COMPLETED
    |                                   |--finder reject--> REJECTED (reports back to Active/Potential)
    |--owner/finder "not a match"--> DISMISSED
COMPLETED: lost & found → RECOVERED; alert off; all other active matches of both reports → DISMISSED
```

Error paths: any action from the wrong role → 403; action in the wrong state → flash warning, no change.

## Gate 2 check
| Criterion | Result |
|-----------|--------|
| Covers all ACs | ✅ LOST/FOUND/MATCH/NOTIF flows above; AUTH/SEC/DASH are CRUD + checks described in Phase 3 |
| Error paths explicit | ✅ validation, upload, model-load, wrong role/state |
| Complexity annotated | ✅ |

**Gate 2: PASSED** → advance to Architecture.
