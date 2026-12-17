# SPARC Phase 2 — Pseudocode: proof of ownership

## Detecting hidden details (OWN-1)

For each *group* of mutually exclusive options, CLIP compares the photo with one sentence per option **plus
"nothing special" sentences** and turns the similarities into probabilities (softmax ×100, like category
suggestion). A detail is kept only if its option wins with probability ≥ 0.6.

```
groups(category) = character  ["Spider-Man", "Batman", "Groot", ...]   "keys with a {X} keychain"
                   brand      category-specific ["BMW", "Audi", ...]   "keys with a {X} logo"
                   tag colour ["orange", "yellow", ...] (keys, bags, ID cards)
detect(image_vector, category):
    for group in groups(category):
        s = 100 * cosine(image, [option sentences] + [none sentences])
        p = softmax(s)
        best = argmax over options
        if p[best] >= 0.6: keep {group, label: best, confidence: p[best]}
```

Calibration on real photos (12 car-key photos + toy figures pasted on): no false character on any photo without a
figure (max 0.24); Spider-Man found 6/6 (0.62–0.96); tag colours and BMW/Audi logos correct at ≥ 0.63.

## Checking a claim (OWN-3, OWN-4)

```
check(claim_text, details, ocr_text, finder_note):
    matched, contradictions = [], []
    for each detected detail d:
        mentioned = options of d.group that the claim mentions (aliases: spiderman = spider-man = spider man)
        if d.label in mentioned: matched += d
        if mentioned - {d.label}: contradictions += d.group        # wrong option, or guessing many
    if distinctive OCR words appear in the claim (same_token, tolerant): matched += "text on the item"
    if distinctive finder-note words appear in the claim:           matched += "finder's note"
    if no details, no OCR words, no note words: return CANNOT_CHECK
    return VERIFIED if matched and not contradictions else NOT_VERIFIED
```

## Attempts and claims (OWN-5 … OWN-7)

```
attempt(user, found, text):
    if failed attempts by user today >= 10: refuse
    check = OwnershipCheck(user, found)
    if check.verified: return verified
    if check.attempts >= 3: send unverified claim to finder; return
    result = check(text, ...)
    if VERIFIED: check.verified = True; send claim "details verified"
    elif CANNOT_CHECK: send claim "could not be checked"
    else: check.attempts += 1; log failure; if attempts == 3: send claim "not verified"
```

The lost report's own text is checked once without counting as an attempt (OWN-7).

## Smart search (OWN-8)

```
search(query):
    category_texts = label + synonyms ("Earphones & Headphones: earbuds, airpods, headset, neckband")
    sims = text_encoder.similarities(query, category_texts)
    cats = categories within 0.05 of the best, if the best passes the encoder's threshold
    return open found items in cats, not reported by the searcher, newest first
           -> show category, location, date only
```

## Blur (OWN-9)

```
on found photo saved: boxes = OCR text boxes (as fractions of width/height)
    blurred = copy of photo with each box (padded) Gaussian-blurred -> saved as <name>_blur.jpg
serving the photo: finder/admin -> original; verified owner -> blurred copy if it exists; others -> 404
```

## Error paths
| Failure | Handling |
|---------|----------|
| CLIP not loaded | no visual details; OCR text + note still checked |
| OCR not loaded | no blur, no text details |
| Every check impossible | CANNOT_CHECK → finder decides |
| Repeated failures | locked per item, daily limit, admin activity log |

**Gate 2: PASSED** (all ACs covered, error paths explicit).
