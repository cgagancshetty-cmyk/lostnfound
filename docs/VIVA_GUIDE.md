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

### Reading text on the photo (OCR)

CLIP can't read. EasyOCR is a second pretrained model: one network finds where text is, and another reads it. On a
found ID card it reads something like *"STUDENT IDENTITY CARD Name: PRIYA NAIR Roll No: 23C5112"*. Note the S read
as 5.

How the "Text on item" score is made (`findit/ai/ocr.py`):
1. Split into words and throw away words printed on *every* card ("student", "identity", "college"), colours and
   department names. Left: `priya`, `nair`, `23c5112`, plus the college name.
2. Compare with the owner. For an ID card, that means their account name, student ID, private details, and from the
   description only long words (5+ letters, e.g. a name) or roll numbers. "CSE 2nd year", "BIT" or "Bangalore" are on
   hundreds of cards, so they never count.
3. Words with digits (roll numbers) must match exactly after fixing look-alikes (S→5, O→0, I/L→1), so `23C5112` =
   `23CS112` but `23CS118` ≠ `23CS112`. Names may differ by one letter (`RAHUI` ≈ `RAHUL`).
4. ID card: a matching roll number/USN alone is a full match (it belongs to one student). Otherwise score =
   matching words ÷ 3, with name + surname + roll number counting as full. A readable card where
   nothing matches scores **0**. Other items: any matching word (a brand, a name written inside) scores **1**;
   nothing matching is *left out*, because an unmentioned brand isn't evidence against.

Its weight is 35 (as important as the description) and, like the photo, it only counts when it exists.

**ID cards get one extra rule** (`apply_id_card_rule` in `findit/ai/matching_engine.py`), because a card names its
owner. What the card's text proves decides the final score:
- **USN matches → 100 %.** A USN belongs to exactly one student.
- **A different USN → at most 30 %.** It is someone else's card. This is checked *before* the name, so two students
  called "Rahul" are not confused.
- **Name matches → at least 85 %.**
- **Only the college short form ("BIT") or city matches → 55 %**, under the 60 % "possible" line.
- Otherwise the normal weighted score.

Measured with photos of two cards found in the Seminar Hall: Priya's card **100 %**, another student's card with the
same description and place **30 %**.

*Q: Isn't 100 % a hard-coded score?* The value is fixed, but it is only given when the evidence is there: the USN read
from the card really matches the owner's. It is a rule ("a unique ID proves the owner"), the numbers live in
`config.py` (`ID_CARD_SCORES`), and the claim and handover steps still check the person.

The extracted words are **never shown** to the other student, only "matches"/"does not match". Honest caveat: the
*photo* of a found card is still shown to a possible owner, like any found-item photo. OCR actually helps here,
because a card with someone else's name drops to "low", and students never see low matches.

## 4. The other four components (simple rules, no AI)

| Component | Rule | Earbuds example |
|-----------|------|-----------------|
| Colour | same 1 · same family (navy~blue) 0.7 · else 0 | black = black → **1.0** |
| Category | same 1 · related (earphones~electronics) 0.5 · else 0 | **1.0** |
| Location | same place 1 · same zone 0.6 · different zone 0 | Canteen and Juice Corner are both in the *Student Life* zone → **0.6** |
| Time | found ≤ 2 days after loss → 1, then falls to 0 at 30 days; found >24 h *before* the loss → 0 | 7 hours later → **1.0** |

## 5. Worked example — the final score

Components for *Wireless earbuds* (lost) vs *Bluetooth earphones* (found):
text 0.88 · image 1.00 · colour 1 · category 1 · location 0.6 · time 1

```
score = 0.35×0.88 + 0.30×1.00 + 0.10×1 + 0.10×1 + 0.10×0.6 + 0.05×1
      = 0.308   + 0.300    + 0.100  + 0.100  + 0.060    + 0.050   = 0.918 → 92 %  (High similarity)
```

### Missing photo → weights are re-normalised

If the finder uploaded **no photo**, the image component is unknown. Treating it as 0 would punish the pair
unfairly, so we leave it out and divide by the weights that are left (0.70):

```
score = (0.308 + 0.100 + 0.100 + 0.060 + 0.050) / 0.70 = 0.618 / 0.70 = 0.88 → 88 %
```

In code: `MatchingEngine.combine()` builds `available = {k: w for k, w in weights.items() if components[k] is not None}`
and divides by `sum(available.values())`.

### Levels

≥ 80 High similarity (owner **and** finder notified) · 60–79 Possible match (owner notified) · < 60 Low.
Admins can change weights and thresholds on the Settings page.

## 6. What happens when someone submits a report (follow the code)

1. `reports/routes.py: report_found()` validates the form and saves the photo (`services/uploads.py`).
2. `matching_service.prepare_report()` builds the search text and stores the text and image vectors in the database
   (so they're computed once, not on every comparison). It also reads the text on the photo once (`ocr_text`).
3. `check_duplicates()` compares the report with other reports of the **same** type; near-identical ones are flagged
   for the admin.
4. `run_matching()` loads all **open** reports of the other type (never the same student's own), calls
   `MatchingEngine.match()`, and saves results in `matches`. The table has a **unique constraint on
   (lost_item_id, found_item_id)**, so re-running never creates duplicates.
5. Notifications are created only when a pair reaches a *new* level, so re-running doesn't spam students.

## 7. Likely viva questions

**Q: Is 92 % the probability that it's the same item?**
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

**Q: Can the AI tell who owns an item?**
Not from how an item looks: two identical black earbud cases look the same to it. It *can* read the text on an item
(OCR): a name and roll number on an ID card that match the owner's account are strong evidence, which is why that
pair scores 90 % and another student's card 57 %. It's still evidence, not proof. The claim step decides.

**Q: Why EasyOCR and not Tesseract or OpenCV?**
Tesseract needs a separate Windows installer and PATH setup; EasyOCR installs with `pip` and runs on the PyTorch we
already have. OpenCV comes in as a dependency of EasyOCR, but we don't need it for anything ourselves.

**Q: Isn't reading names on ID cards a privacy problem?**
That's why the text is stored privately (only the finder who photographed it and admins see it), never put in
alerts or descriptions, and reasons never quote it. There is no face recognition.

**Q: What if OCR misreads the name?**
One wrong letter in a name, or S/5 and O/0 mix-ups in roll numbers, are tolerated. If it's unreadable, the component
just doesn't count (or counts against for an ID card), and description, colour, place and time still decide.

**Q: How do you stop people from seeing private data?**
Photos are served only to the reporter, admins and the other side of a match. Alerts are built from public fields
with e-mails and phone numbers removed. Owner and finder see each other only as "Owner"/"Finder". Private
identifying details are never shown to finders.

**Q: What stops a fake student from claiming someone else's item?**
They never see it. Found items show only category, place and date until the claimant describes a hidden detail
that FindIT stored privately: a keychain character, car logo or tag colour that CLIP saw on the photo, text read by
OCR, or the finder's private note. Naming a wrong detail or listing several to guess counts as wrong; there are 3
attempts per item and 10 per day. Even a verified claim only goes to the finder, who decides.

**Q: How does CLIP "see" a Spider-Man keychain without training?**
Zero-shot, like category suggestion: the photo is compared with sentences such as "a photo of keys with a Spider-Man
keychain", "… with a Batman keychain" and "a photo of keys with a plain keychain". Softmax turns the similarities
into probabilities, and a detail is stored only if one option wins with ≥ 60 %. The "plain" sentences are the
trick: without them, almost every detail looked likely on ordinary key photos.

**Q: How are names blurred?**
EasyOCR returns the box around each word. Pillow blurs those boxes in a copy of the photo. Other students only ever
get the copy; the original goes to the finder and admins.

**Q: How does it know a bottle is stainless steel, tall and slim, with a screw cap?**
Material and lid are CLIP zero-shot again: the photo is compared with "a photo of a stainless steel water bottle"
and "a photo of a plastic water bottle", and the answer is kept only if it is ≥ 60 % sure. Shape needs no model at
all: the object's outline is separated from the background and its height is divided by its width. We tried CLIP for
shape first, and it called tall bottles "short and wide", so we measured instead.

**Q: Can it tell the size?**
No, and it doesn't pretend to. A photo has no scale: a 500 ml bottle close to the camera looks like a 1 litre bottle
further away. The student adds the size in the description if it matters.

**Q: How does search by photo work, and can't someone use it to see the found photos?**
The student's photo becomes a CLIP vector and is compared (cosine similarity) with the stored vector of each open
found photo, exactly as in matching. The list is sorted by similarity, but it only shows category, place, date and
"Looks similar / Looks very similar". The found photos stay locked until the student passes the hidden-details check,
and their own photo is never saved. We don't filter by CLIP's category guess, because a wrong guess (car key →
"electronic accessory") would hide the right item.

**Q: Why a 4-digit handover code? Can't it be guessed?**
It protects one moment: handing the item to a person standing in front of you. The person collecting it has 5 tries
out of 10,000 codes (0.05 %), then it locks and only the real owner, who is logged in, can make a new one. It is made
with `secrets` (not `random`), compared with `hmac.compare_digest`, works once, and never appears in a notification,
so someone reading the owner's notifications doesn't get it. The match records who checked it and when.

**Q: What if the student doesn't know where they lost it?**
Location is optional on the lost form ("Not sure – somewhere on campus"). The location score is then missing, so it
is left out and the other weights are re-normalised, exactly like a missing photo. The community alert says
"missing on campus" and the match reasons say the location was left out.

**Q: How does FindIT decide two places are "nearby"?**
Every campus location belongs to a zone (Academic, Student Life, Sports, Hostel, Entrance). The same place scores 1,
two places in the same zone 0.6, and different zones 0. It's simple to set up and explain; the trade-off is that two
neighbouring buildings in different zones count as far apart, so the admin should group places sensibly.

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
3. Back as Priya: open the notification, then the match page. Point at the score and the reasons. The found photo is
   locked: she describes the bottle, the claim goes to Rahul (bottles without hidden details are checked by the finder).
4. Rahul accepts → the photo unlocks for Priya and she sees a **4-digit handover code** → chat → Rahul types her code
   on his match page ("Check code") → the case closes as recovered, recording that the finder checked the code.
   (Or show the admin *Handover desk* on *Admin → Matches*: match number + code.)
5. Log in as admin: dashboard charts, the AI engine status card (shows the pretrained models and OCR), Settings weights.
6. Optional, OCR: print or neatly write a card "STUDENT IDENTITY CARD · Name: PRIYA NAIR · Roll No: 23CS112". Log in
   as `rahul@college.edu`, report it found at the Seminar Hall with a photo of it. The form shows the text it read.
   Priya (who has a lost ID card in the demo data) gets a high match where *Text on item* is 100 %. Or run `python scripts/demo_matching.py` and look at lost #4: card #105 (her name) vs #106 (someone else's).

7. Proof of ownership: as Rahul, report keys found with a photo of keys that have a cartoon keychain. His report
   shows the hidden detail CLIP saw. As Aarav, use **Search** → "car keys" → *This might be mine*: "keys with a
   Batman keychain" is refused; as Priya, "keys with a Spider-Man keychain" unlocks the photo.

8. Search by photo: as Aarav, *Search* → upload any photo of keys → the found keys come first, labelled
   "Looks very similar", with no photo shown.

Before the demo, run `python scripts/photo_similarity.py <folder>` on your own photos to check the scores.
