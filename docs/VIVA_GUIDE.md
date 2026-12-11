# FindIT — Study & Viva Guide

Read this with `findit/ai/matching_engine.py` open. Every number below is real output from the pretrained models
(`python scripts/demo_matching.py`).

## 1. The idea in one sentence

Each report becomes a set of features (text vector, photo vector, colour, category, place, time). For every
lost/found pair we score each feature from 0 to 1, take a **weighted average of the features that exist**, and
show the result as a percentage with reasons.

## 2. How text becomes numbers (embeddings)

`all-MiniLM-L6-v2` reads a sentence and outputs **384 numbers** (a vector). The model was trained so that sentences
with similar meaning get vectors pointing in a similar direction. We compare two vectors with **cosine similarity**:

```
cos(A, B) = (A · B) / (|A| × |B|)        1 = same direction, 0 = unrelated
```

Real values for the query *"Black wireless earbuds inside a small charging case."*:

| Found description | raw cosine | rescaled |
|-------------------|-----------:|---------:|
| Black Bluetooth earphones with a storage box. | 0.68 | 0.79 |
| Black over-ear headphones | 0.62 | 0.69 |
| Brown leather wallet with cards | 0.28 | 0.13 |
| Blue steel water bottle with dents. | 0.24 | 0.07 |
| Casio fx-991 scientific calculator | −0.01 | 0.00 |

The first row shares almost **no words** with the query ("earbuds/earphones", "case/box"), yet scores highest. That
is the point of semantic embeddings: TF-IDF would need a hand-made synonym list.

**Why rescale?** Unrelated sentences still get a raw cosine of about 0.2, so 0.2 → 0 and 0.8 → 1 linearly
(`rescale()` in `text_processing.py`). This makes the percentages easier to read; it does not change the ranking.

## 3. How photos become numbers

CLIP ViT-B/32 turns a photo into **512 numbers**. Two photos of the same object had a raw cosine of about 0.95–0.97;
different objects about 0.78–0.84 in our drawn demo pictures (real photos of unrelated things are usually around
0.5). Rescaling 0.65 → 0 and 0.95 → 1 spreads these out.

**Category suggestion (zero-shot):** CLIP also embeds sentences like *"a photo of a water bottle"* into the same
space. The photo is compared with 26 such sentences, the similarities go through a **softmax** (turned into
probabilities), and the probabilities of the sentences belonging to each category are added up. *"Zero-shot"*
means the model was never trained on our categories; we only describe them in words. Below 40% confidence we don't
pre-fill the category; we show the guesses and let the student choose.

## 4. The other four components (simple rules, no AI)

| Component | Rule | Earbuds example |
|-----------|------|-----------------|
| Colour | same 1 · same family (navy~blue) 0.7 · else 0 | black = black → **1.0** |
| Category | same 1 · related (earphones~electronics) 0.5 · else 0 | **1.0** |
| Location | `1 − distance / 600 m`, same zone ≥ 0.5 | Canteen (180, 280) to Juice Corner (220, 300): √(40² + 20²) = 44.7 m → 1 − 44.7/600 = **0.93** |
| Time | found ≤ 2 days after loss → 1, then falls to 0 at 30 days; found >24 h *before* the loss → 0 | 7 hours later → **1.0** |

## 5. Worked example — the final score

Components for *Wireless earbuds* (lost) vs *Bluetooth earphones* (found):
text 0.88 · image 1.00 · colour 1 · category 1 · location 0.93 · time 1

```
score = 0.35×0.88 + 0.30×1.00 + 0.10×1 + 0.10×1 + 0.10×0.93 + 0.05×1
      = 0.308   + 0.300    + 0.100  + 0.100  + 0.093     + 0.050   = 0.951 → 95 %  (High similarity)
```

### Missing photo → weights are re-normalised

If the finder uploaded **no photo**, the image component is unknown. Treating it as 0 would punish the pair
unfairly, so we leave it out and divide by the weights that are left (0.70):

```
score = (0.308 + 0.100 + 0.100 + 0.093 + 0.050) / 0.70 = 0.651 / 0.70 = 0.93 → 93 %
```

In code: `MatchingEngine.combine()` builds `available = {k: w for k, w in weights.items() if components[k] is not None}`
and divides by `sum(available.values())`.

### Levels

≥ 80 High similarity (owner **and** finder notified) · 60–79 Possible match (owner notified) · < 60 Low.
Admins can change weights and thresholds on the Settings page.

## 6. What happens when someone submits a report (follow the code)

1. `reports/routes.py: report_found()` validates the form and saves the photo (`services/uploads.py`).
2. `matching_service.prepare_report()` builds the search text and stores the text and image vectors in the database
   (so they're computed once, not on every comparison).
3. `check_duplicates()` compares the report with other reports of the **same** type; near-identical ones are flagged
   for the admin.
4. `run_matching()` loads all **open** reports of the other type (never the same student's own), calls
   `MatchingEngine.match()`, and saves results in `matches`. The table has a **unique constraint on
   (lost_item_id, found_item_id)**, so re-running never creates duplicates.
5. Notifications are created only when a pair reaches a *new* level, so re-running doesn't spam students.

## 7. Likely viva questions

**Q: Is 95 % the probability that it's the same item?**
No. It's a weighted similarity score for ranking. It isn't calibrated on real outcomes, which is why ownership is
confirmed in the claim step with a private detail only the owner knows.

**Q: Why not just compare words?**
Students describe the same thing differently ("earbuds" vs "Bluetooth earphones"). Embeddings capture meaning; the
table in §2 shows the difference. TF-IDF is kept only as an offline fallback.

**Q: Why these weights?**
Description and photo carry the most information about the object itself (35 + 30 = 65 %). Colour, category and
location are coarser hints, and time is weakest because people misremember times. They are a starting point and
can be tuned on the admin Settings page.

**Q: What if the model can't be downloaded?**
The loaders catch the error and switch to TF-IDF text matching and handcrafted image features (colour histogram +
edge directions). The admin dashboard shows which backend is active. The app never crashes because of a model.

**Q: Can the AI tell who owns an item, or read a serial number?**
No. It only measures visual and textual similarity. Two identical black earbud cases look the same to it.

**Q: How do you stop people from seeing private data?**
Photos are served only to the reporter, admins and the other side of a match. Alerts are built from public fields
with e-mails and phone numbers removed. Owner and finder see each other only as "Owner"/"Finder". Private
identifying details are never shown to finders.

**Q: How would it scale?**
Matching is O(n) per new report with cached vectors, which is fine for thousands of reports. For a big university
you would use a vector index (e.g. FAISS) and a background job queue.

**Q: What does `@declared_attr` in models.py do?**
`LostItem` and `FoundItem` share many columns through `ReportMixin`. Foreign keys and relationships in a mixin must
be created separately for each table, and `@declared_attr` does that.

## 8. Five-minute live demo script

1. Log in as `priya@college.edu`, report a lost **black water bottle** near the Library, with a photo.
2. Log in as `rahul@college.edu`, *Report Found*: upload a photo of the same bottle. Show the AI filling in category,
   colour and description. Pick the Library and submit. "Your report matches 1 lost-item report."
3. Back as Priya: open the notification, then the match page. Point at the score, the reasons and the photos side by side.
4. Claim with a private detail → Rahul accepts → chat → Priya clicks *I received my item*.
5. Log in as admin: dashboard charts, the AI engine status card (shows the pretrained models), Settings weights.

Before the demo, run `python scripts/photo_similarity.py <folder>` on your own photos to check the scores.
