# SPARC Phase 2 — Pseudocode: photo-only reporting

```
analyse(photo):
    vec = CLIP(photo)
    category = zero-shot categories (>= 40 %)
    colour = CLIP colour if >= 50 % sure
             else CLIP colour if pixel and CLIP colours are both neutral (black/grey/silver/white),
                  CLIP >= 35 % and >= 2x its second answer
             else pixel colour
    for group in ATTRIBUTES[category]:          # material, type, lid, strap ...
        p = softmax(100 * cos(vec, sentences of the group))
        keep best option if p >= 60 %
    if bottle: shape = outline(photo)            # h/w >= 2.5 tall and slim, <= 1.6 short and wide, else nothing
    description = template(colour, before-words, noun or type, after-phrases)

report_lost(form):
    if photo: analysis = analyse(saved photo)
    category = form or analysis or error "choose a category"
    name = form or AI type or category label
    description = form or template (AI attributes only if the category is the AI's)

browser: if photo > 1.5 MB or > 1600 px -> draw on canvas at <= 1600 px -> JPEG 85 % -> upload that
```

Error paths: unreadable photo → analysis error, manual form; no CLIP → pixel colour, no attributes; messy outline →
no shape. Cost: ~25 extra text prompts per photo, cached after the first time.

**Gate 2: PASSED.**
