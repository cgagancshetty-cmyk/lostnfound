# SPARC Phase 2 — Pseudocode: reading text on items (OCR)

## Reading a photo (OCR-1, OCR-8)

```
read_text(photo):
    if reader not available: return None            # "not tried" -> retried later if OCR becomes available
    img = open photo, shrink so the longest side <= 1280 px
    try: boxes = easyocr.readtext(img)
    except error: log it; return None
    keep boxes with confidence >= 0.3, in reading order
    return joined text, max 500 characters           # "" means "read, nothing found"
```

## Tokens (OCR-5)

```
tokens(text):
    split lower-cased text on anything that is not a letter or digit
    drop words shorter than 3 characters

distinctive(tokens):
    drop common words, colours, category words, words printed on every card
    drop pure numbers shorter than 5 digits (years, dates)

same_token(a, b):
    if a or b contains a digit:                      # roll / registration numbers
        replace look-alikes (o->0, i,l->1, s->5, b->8, z->2) in both
        return a == b                                # exact: 23CS045 == 23C5045, != 23CS046
    if a == b: return True
    if both have >= 5 letters: return similarity(a, b) >= 0.8   # RAHUI ~ RAHUL
    return False
```

## "Text on item" score (OCR-3, OCR-4)

```
owner_side(lost):
    if lost or found is an ID card: owner's name + student ID + private details      # not "CSE 2nd year"
    else: lost report text + text on the owner's photo + owner's name/ID/private details

text_on_item_similarity(found_text, owner_side_text, is_id_card):
    F = distinctive(tokens(found_text))              # what is written on the found item
    if F is empty: return None                       # nothing useful read -> component left out
    O = tokens(owner_side_text)
    matched = number of words in F that are same_token as some word in O
    if not is_id_card:
        return 1 if matched else None                # a matching brand/name agrees; no match says nothing
    if matched == 0:
        return 0 if |F| >= 2 else None               # a readable card with someone else's details
    return min(1, matched / min(3, |F|))             # name + surname + roll no. = full
```

Complexity: O(|F|·|O|) comparisons, both are small (tens of words). Reading the photo dominates (≈ 2–5 s on CPU).

## ID-card hint on the found form (OCR-7)

```
looks_like_id_card(text):
    return at least 2 of {identity, student, card, roll, reg, registration, usn, enrolment, college,
                          university, institute, valid} appear in tokens(text)

analyse_photo(photo):
    ... existing CLIP suggestion ...
    text = read_text(photo)
    if CLIP is not confident and looks_like_id_card(text):
        suggest category ID Card ("text on the photo looks like an ID card")
    return suggestions + text (shown only to the person uploading)
```

## Error paths

| Failure | Handling |
|---------|----------|
| `easyocr` not installed / model download fails | `available = False`, `load_error` saved, component never computed |
| `FINDIT_OCR=none` or `FINDIT_DISABLE_MODELS=1` | same as above, no import attempted |
| OCR raises on one photo | logged, report saved without text |
| Old database without the new columns | missing columns are added at start-up |

## Gate 2 check
| Criterion | Result |
|-----------|--------|
| Covers all ACs | ✅ OCR-1/8 reading, OCR-3/4/5 scoring, OCR-7 hint; OCR-2/6/9 are architecture/route rules (Phase 3) |
| Error paths explicit | ✅ table above |

**Gate 2: PASSED.**
