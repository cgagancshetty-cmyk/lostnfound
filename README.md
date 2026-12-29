# FindIT – AI-Powered Campus Lost and Found Recovery System

FindIT is a web application for colleges. Students report lost or found belongings (ID cards, earphones, bottles,
books, calculators, wallets, keys, bags, watches…), and a **local AI matching engine** pairs lost reports with found
reports. It uses semantic text similarity, image similarity, colour, category, location and time, and explains
every score.

Built with Python · Flask · SQLite/SQLAlchemy · Sentence-Transformers · CLIP · scikit-learn · Bootstrap 5 · Chart.js.

> Developed with the [ruflo](https://github.com/ruvnet/ruflo) **SPARC** workflow (Specification → Pseudocode →
> Architecture → Refinement → Completion, with quality gates). The phase documents are in [`docs/sparc/`](docs/sparc/).

| Match with explanation | Zero-effort found report |
|---|---|
| ![Match detail](docs/screenshots/06-match-detail.png) | ![Found report with AI suggestions](docs/screenshots/04-report-found-ai.png) |
| **Student dashboard** | **Admin dashboard** |
| ![Student dashboard](docs/screenshots/02-student-dashboard.png) | ![Admin dashboard](docs/screenshots/11-admin-dashboard.png) |

---

## 1. Problem statement

Lost-and-found on most campuses means posting in WhatsApp groups or filling in long forms at the security office.
Messages get buried, nobody connects "lost black earbuds near the canteen" with "found Bluetooth earphones at the
juice corner", and phone numbers end up shared with strangers.

## 2. Objectives

1. Make reporting fast. A found item needs only a photo and a location.
2. Automatically and continuously match lost and found reports with real AI models that run locally.
3. Explain each match (score + reasons + photos side by side) so students can judge it.
4. Keep lost reports active and visible to the community until the item is found.
5. Protect privacy: no public contact details, private photos, an anonymous claim chat.
6. Give administrators moderation tools and statistics.

## 3. Features

| Area | What you can do |
|------|-----------------|
| Students | Register/login · report lost **and** found items with **zero-effort AI suggestions**: just a photo, place and time; the AI fills in category, colour, material, type, lid/strap, shape and a description (all editable, description optional) · big phone photos are shrunk in the browser before upload · location optional for lost items ("Not sure") · private identifying details · My Reports · Potential Matches · Notifications · Community Alerts · mark recovered / withdraw |
| AI matching | Runs automatically on every new lost **and** found report · hybrid score of 6 components, plus **text read from the photo** (names and roll numbers on ID cards, brands) · missing info handled by re-normalising weights · configurable weights & thresholds · explanations · duplicate-report detection |
| Proof of ownership | Found items keep **hidden details** that possible owners never see: a keychain character, car logo or tag colour that CLIP sees on the photo, the text read on it, and a private note from the finder. Photo, name and description stay **locked** until the claimant describes a hidden detail correctly (3 attempts, one guess per kind of detail, 10 wrong attempts per day). Names and numbers on found photos are **blurred** for everyone except the finder and admins |
| Smart search | "airpods", "purse", "car key" → FindIT understands the meaning, picks the category and lists found items showing only category, place and date. "This might be mine" asks for a description first |
| Search by photo | Upload an older photo of your own item on *Search*: open found items are ranked by how similar their photos look (same image model as matching). Results still show only category, place, date and a coarse "Looks similar / very similar" label, never the found photo; your photo is not saved |
| Safe handover | Claim with proof of ownership (checked automatically) → finder accepts/rejects → in-app messages (owner/finder shown by role only) → the owner gets a **one-time 4-digit handover code** → the finder, or an admin at the security desk (*Admin → Matches → Handover desk*), enters it before giving the item back (5 wrong codes lock it until the owner makes a new one). The owner can still confirm "I received my item" |
| Community | Anonymous alerts for unfound items (contact details stripped) · "I saw something" sightings without claiming · "I found it" pre-fills the found form · new found reports are matched against every open lost report |
| Admin | Dashboard with stats and Chart.js charts · manage/verify/flag/close/reopen reports · all matches incl. low similarity · enable/disable users · campus locations grouped into zones · matching weights/thresholds · re-run matching · activity log · AI model status |
| Security | Werkzeug password hashing · CSRF on every form · role-based access · server-side validation · upload whitelist + content check + size limit + random names + EXIF stripping · permission-checked photo serving · open-redirect protection · secrets from `.env` |

## 4. System architecture

```
Browser (Bootstrap 5, Chart.js, app.js)
        │  HTTP (forms + one AJAX call for photo analysis)
Flask blueprints: auth · main · reports · matches · community · admin
        │
Service layer: matching_service · lifecycle (claim workflow) · alerts · notifications · uploads · settings · queries
        │                                    │
SQLAlchemy models ── SQLite         AI layer (no Flask, no DB):
(instance/findit.db)                  text_processing.py   Sentence-Transformers  → TF-IDF fallback
                                      image_processing.py  CLIP (embeddings + zero-shot category) → handcrafted fallback
                                      ocr.py               EasyOCR (text on photos) → component left out
                                      matching_engine.py   hybrid weighted score + explanations
```

Imports only point downwards, so the AI engine can be used and tested on its own (`scripts/demo_matching.py`).
More detail: [docs/sparc/03-architecture.md](docs/sparc/03-architecture.md).

### Project structure

```
config.py                 configuration (reads .env)
run.py                    start the development server
requirements.txt
findit/
  __init__.py             create_app() factory
  models.py               database tables
  forms.py                Flask-WTF forms (server-side validation)
  decorators.py           admin_required / student_required
  cli.py                  flask commands (init-db, create-admin, seed-demo, download-models, rematch)
  seed.py                 creates tables + default campus locations
  demo_data.py            demo users/reports with drawn photos
  ai/                     text_processing.py · image_processing.py · matching_engine.py
  services/               business logic
  auth/ main/ reports/ matches/ community/ admin/    routes (blueprints)
  templates/  static/     Jinja2 templates, CSS, JS, vendored Bootstrap/Chart.js (works offline)
instance/                 findit.db and uploads/ (created automatically, not committed)
tests/                    pytest suite
scripts/demo_matching.py  run the engine on sample_data/ from the command line
sample_data/              sample reports for the demo script
docs/sparc/               SPARC phase documents
```

## 5. Technology stack

| Layer | Technology |
|-------|------------|
| Frontend | HTML5, CSS3, JavaScript, Bootstrap 5.3, Bootstrap Icons, Chart.js 4 (all served locally) |
| Backend | Python 3.10+, Flask 3, Flask-Login, Flask-WTF (CSRF), Werkzeug |
| Database | SQLite + SQLAlchemy ORM (Flask-SQLAlchemy) |
| AI/ML | sentence-transformers (`all-MiniLM-L6-v2`, `clip-ViT-B-32`), EasyOCR, PyTorch (CPU), scikit-learn, NumPy, Pillow |
| Testing | pytest, pytest-cov |

## 6. Database schema

| Table | Purpose | Important columns |
|-------|---------|-------------------|
| `users` | students & admins | `email` (unique), `password_hash`, `role`, `is_enabled` |
| `campus_locations` | places on campus | `name` (unique), `zone` (area of campus, e.g. Academic, Hostel) |
| `lost_items` | lost reports | `user_id` FK, `category`, `description`, `colour`, `location_id` FK, `lost_at`, `identifying_marks` (private), `image_filename`, `ocr_text` (private), `status`, `search_text`, cached `text_embedding` / `image_embedding` + model ids, `needs_review` |
| `found_items` | found reports | same + `found_at`, `handover_point`, `is_verified`, `ai_suggested_category`, `ai_confidence`, `source_alert_id`, private `finder_note`, `visual_details_json` (hidden details) and `blurred_filename` |
| `matches` | AI results | `lost_item_id` FK, `found_item_id` FK, **unique pair**, `score`, `level`, 6 component scores + `ocr_score`, `reasons_json`, `status` (claim workflow), `claim_message`, `claim_check` (verified / not_verified / cannot_check), `handover_code`, `handover_attempts`, `handed_over_at`, `handed_over_by_id` FK |
| `ownership_checks` | proof-of-ownership attempts | `found_item_id` FK, `user_id` FK, **unique pair**, `attempts`, `verified`, `method`, `burned_groups`, `matched` |
| `match_messages` | owner↔finder chat | `match_id` FK, `sender_id` FK, `body` |
| `notifications` | in-app notifications | `user_id` FK, `kind`, `title`, `message`, `link`, `is_read` |
| `community_alerts` | anonymous alerts | `lost_item_id` FK (unique), `title`, `message`, `category`, `is_active` |
| `sightings` | "I saw something" | `alert_id` FK, `reporter_id` FK, `location_id`, `seen_at`, `note` |
| `system_settings` | admin-edited weights/thresholds | `key`, `value_json` |
| `activity_logs` | admin activity feed | `user_id`, `action`, `details` |

Every table has primary keys, foreign keys, `created_at` / `updated_at` timestamps where useful, and indexes on
frequently filtered columns (status, category, dates, user ids, `(user_id, is_read)`).

Report statuses: **Active**, **Potential Match**, **Under Verification**, **Recovered**, **Closed**.

## 7. The AI matching algorithm

When a report is saved, FindIT:

1. Builds a **search text**: `"<colour> <name>. Category: <category>. Brand: <brand>. <description>. <private details>"`.
2. Computes and caches a **text embedding** with Sentence-Transformers `all-MiniLM-L6-v2` (384 numbers).
3. If there is a photo, computes and caches an **image embedding** with CLIP ViT-B/32 (512 numbers).
4. If there is a photo, reads the **text on it** with EasyOCR (stored privately).
5. Compares the report with every open report of the opposite type (never with the same user's reports).

For each pair, six similarities between 0 and 1 are computed, plus a seventh when the found item's photo has text on it:

| Component | How | Default weight |
|-----------|-----|---------------:|
| Text | cosine similarity of the text embeddings | 35 % |
| Image | cosine similarity of the image embeddings | 30 % |
| Colour | same colour 1 · same family (navy/blue, grey/silver…) 0.7 · multicolour 0.3 · else 0 | 10 % |
| Category | same 1 · related (earphones/electronics…) 0.5 · else 0 | 10 % |
| Location | same place 1 · same zone (area of campus) 0.6 · different zone 0 | 10 % |
| Time | found ≤ 2 days after loss 1 · linear decrease to 0 at 30 days · found > 24 h *before* loss 0 | 5 % |
| Text on item | words read from the found photo that match the owner (see below) | +35 (extra) |

**Final score** = weighted average × 100, using **only the components that are available**:

```
score = 100 × Σ(weightᵢ × similarityᵢ) / Σ(weightᵢ)      for every available component i
```

Example: if one report has no photo, the image weight (30 %) is dropped and the others are scaled up
(text becomes 35/70 = 50 %). Missing data neither helps nor hurts. The same applies to location: a student
who doesn't know where they lost something picks **"Not sure – somewhere on campus"**, the location component is
left out, and the match reasons say so.

Raw cosine values of unrelated items are not 0 (≈0.1–0.2 for MiniLM, ≈0.5 for CLIP), so each backend's values are
linearly rescaled to 0–1 (`RESCALE` in `text_processing.py` / `image_processing.py`) to make percentages readable.

| Score | Level | Action |
|------:|-------|--------|
| 80–100 | High similarity | owner **and** finder notified |
| 60–79 | Possible match | owner notified |
| < 60 | Low similarity | stored (≥ 40) for admins only |

Each match stores human-readable reasons, e.g. *"Similar item descriptions. Same colour (black). Same category.
Nearby reported locations (Canteen and Juice Corner, both in the Student Life area)."*

> ⚠️ The score is a **similarity ranking**, not a calibrated probability that two items are the same object.
> Ownership is confirmed by the owner's proof in the claim workflow.

**Text on item (OCR):** EasyOCR reads the text on the found item's photo, e.g. *"STUDENT IDENTITY CARD Name: PRIYA
NAIR Roll No: 23CS112"*. Words printed on every card (college, student, identity…), colours and department names are
ignored, and so are city names. The rest is compared with the owner's details. For ID cards these are the owner's
account name, student ID, private details, and the long words (5+ letters) and roll numbers in the lost description,
so a name typed there counts but a college short form like "BIT" does not. For other items they are the whole lost
report. Small OCR mistakes are tolerated (`RAHUI` = `RAHUL`,
`23C5112` = `23CS112`), but a classmate's roll number one digit away is not.

| Situation | Score |
|-----------|------:|
| Ordinary item, a word matches (brand, a name written inside) | 1 |
| Ordinary item, nothing matches | left out: an unmentioned brand is not evidence against |
| ID card, roll number / USN matches | 1 (a USN belongs to one student) |
| ID card, otherwise | share of matching words, 3 (name, surname, roll no.) = 1 |
| ID card with a readable name/number, nothing matches | 0 |

The extracted text is **private**: only the student who uploaded the photo and admins see it, and the reasons only
say "matches"/"does not match". (The photo itself is still shown to a possible owner, like every found-item photo,
but a card with someone else's name now scores low, and students are never shown low matches.) There is no face
recognition.

**ID card rule.** An ID card names its owner, so for ID cards what the card's text proves decides the final score
instead of the weighted average:

| Text on the found ID card | Final score |
|---|---:|
| USN / roll number matches the owner's (account student ID, private details or lost description) | **100 %** |
| A different USN than the one the owner gave: someone else's card | at most **30 %** |
| Name matches (account name, private details, or a 5+ letter word in the lost description) | at least **85 %** |
| Only the college short form (e.g. "BIT") or city matches | **55 %** (below "possible") |
| Nothing readable or nothing matches | the normal weighted score |

The USN is checked before the name, so two students with the same name are not confused. The four values are in
`ID_CARD_SCORES` in `config.py`. Measured on the demo photos of two ID cards found in the Seminar Hall (real OCR):
Priya's own card scored **100 % (high)**, another student's card with the same description and place **30 %
(low)**. Each photo took about 2 seconds to read on a CPU.

**Zero-effort reporting (lost and found):** a photo is enough. `ai/attributes.py` and the analysis in
`reports/routes.py` work out:

| What | How | Measured |
|------|-----|----------|
| Category | CLIP zero-shot: "a photo of wireless earbuds in a charging case", … | see §12 |
| Colour | CLIP ("a photo of a black water bottle", …) when ≥ 50 % sure, otherwise counting pixels after removing the background. When the pixels say black/grey/silver/white, CLIP may pick between those four at ≥ 35 % (and twice as sure as its 2nd answer) | real bottle photos: pixels alone right 1/10 (shading turns black into grey, white into silver); CLIP right every time it was ≥ 50 % sure. The neutral-colour rule changed 3 of 141 real photos, all correctly (black headphones, black wallet, silver keys); allowing any colour at 35 % turned black laptops "purple" |
| Material, type, lid, strap, frame… | CLIP zero-shot per group of options (stainless steel / plastic; backpack / sling bag / …; analog / digital / smartwatch; screw cap / flip-top / straw lid…), kept only if ≥ 60 % sure | wallets (leather bifold), metal straps and lids were right; below 60 % answers were often wrong, so they are dropped |
| Shape of bottles | NumPy, no model: the object's outline (pixels that differ from the background) → tall and slim if ≥ 2.5× taller than wide, short and wide if ≤ 1.6×; nothing if the outline is messy | right on every bottle photo with a clean outline; CLIP's own "tall/short" guesses were often wrong, so they are not used |
| Text on it | EasyOCR (see above) | |

A template turns this into e.g. *"Black stainless steel water bottle, tall and slim, with a screw cap."* The name
becomes the type when known ("Backpack" rather than "Bag"). If CLIP is unsure but the photo's text looks like an ID
card ("student", "identity", "roll"…), ID Card is suggested. The student can change everything, and their own words
always win. **Size cannot be measured from a photo** (no scale: a small bottle close up looks like a big one far
away), so the form asks the student to add it to the description if it matters. Without a photo the student must
choose a category and give a name and a short description.

**Fallbacks** (used automatically if a model cannot be downloaded or loaded; shown on the admin dashboard):
- Text → TF-IDF (word + character n-grams) with a small campus synonym list (earbuds = earphones = headphones…).
- Image → handcrafted descriptor: colour histogram of the foreground + grid of edge-orientation histograms.
  It compares appearance only and cannot recognise object types, so no category suggestion is made in this mode.

### Model choice and trade-offs

| Model | Size | Why |
|-------|------|-----|
| `sentence-transformers/all-MiniLM-L6-v2` | ~90 MB | fast on CPU, good for short descriptions |
| `clip-ViT-B-32` | ~600 MB, ~1 GB RAM | one model gives image embeddings **and** category suggestions |
| EasyOCR (English) | ~95 MB + OpenCV/torchvision | installs with pip only (Tesseract needs a separate Windows installer); runs on the same PyTorch |

On a low-memory laptop set `FINDIT_IMAGE_MODEL=none`. Matching still works with the lightweight image features,
but photos are compared less accurately and categories are not suggested. `FINDIT_OCR=none` turns text reading off
(saves ~2 s per photo); the "Text on item" component is then simply left out.

### Proof of ownership (hidden details)

If the photo of a found item were shown to every possible owner, anyone could describe it back and claim it. So the
photo, name, description, colour and brand of a found item are hidden until the claimant proves the item is theirs.
No new model is used: the CLIP and EasyOCR models FindIT already has are enough.

1. **When an item is reported found**, FindIT stores hidden details privately:
   - **Things CLIP sees.** For each group of options (which cartoon/superhero character is on a keychain or
     sticker, which car logo, which tag colour) CLIP compares the photo with one sentence per option *plus*
     "nothing special" sentences, e.g. "a photo of keys", "a photo of keys with a plain keychain". A detail is kept
     only if one option wins with ≥ 60 % (keys) or ≥ 80 % (other items). Measured on real photos: on 12 key photos
     without a figure no character scored above 24 %; a Spider-Man figure on keys scored 62–96 %; the Audi logo and
     orange tag on a real car key were detected correctly.
   - **Text on the item** read by OCR (a name written on a bottle, the name and roll number on an ID card).
   - **The finder's private note** ("Anything only the owner would know?").
   The finder sees these on their report and can remove a wrong AI detail.
2. **A claimant describes the item in their own words** (from a match, or from search). `ai/visual_details.py`
   checks the description with keyword rules (Spider-Man = spiderman = spider man):
   - *verified* if at least one strong detail is named correctly (character, logo, OCR words, a distinctive word of
     the finder's note; ID cards need two OCR words, e.g. name + roll number) and nothing contradicts it;
   - naming a *different* character or logo, or listing three or more options to guess, is a contradiction, and
     that kind of detail can't be used again (one guess per kind of detail);
   - a tag colour is weak: easy to guess, so it never verifies alone and never counts against the owner;
   - details that appear in someone else's public community alert are no secret and don't count;
   - if the item has no hidden details at all, the description goes straight to the finder ("could not be checked").
3. **Limits:** 3 wrong attempts per item, then the claim goes to the finder marked *not verified*; 10 wrong attempts
   per student per day. Failures are in the admin activity log. Error messages never say which detail was wrong.
4. **Verified:** the photo is unlocked (with text blurred), the claim goes to the finder marked *details verified*.
   The finder always makes the final handover decision.
5. An owner who already wrote the detail in their lost report ("Spider-Man keychain attached") is verified
   automatically when they open the match. This check doesn't use up an attempt.

**Blurring.** EasyOCR returns where each piece of text is. FindIT saves a copy of every found photo that contains
text with those areas Gaussian-blurred (Pillow). Only the finder and admins ever receive the original; the photo URL
returns the blurred copy to a verified owner and a 404 to everyone else.

**Smart search.** The query is compared with each category's name and typical words ("earbuds, airpods, neckband…")
using the sentence model (TF-IDF without it). Categories within 0.05 of the best are searched. Results show only
category, place and date: search never looks at the hidden details, so results can't leak them.

**Search by photo.** The student's photo is turned into a CLIP vector (in memory, never saved) and compared with the
stored vector of every open found photo, using the same cosine similarity and rescaling as the matching engine.
Items are sorted by that similarity; ≥ 0.70 is labelled "Looks very similar", ≥ 0.40 "Looks similar". The exact
score is not shown, because it would help someone probe what a hidden photo looks like. Words typed next to the photo
narrow the categories; CLIP's own category guess is deliberately *not* used as a filter, because in testing it called
a car key an "electronic accessory" and hid the right item. Measured on 129 real photos, each "re-taken" (cropped,
tilted, lighter/darker): the true item came first 81 % of the time and in the top 3 95 % of the time; 0.5 % of other
items reached "Looks very similar".

**Handover code.** When the finder accepts a claim, `secrets.randbelow(10000)` makes a 4-digit code that only the
owner sees on their match page (never in a notification). The finder or the security desk types it before handing the
item over; it is compared with `hmac.compare_digest`, works once, and is locked after 5 wrong tries. The match records
who checked it and when.

## 8. Installation (Windows, macOS, Linux)

Requirements: **Python 3.10 – 3.13**, ~2 GB free disk space for the AI models, internet the first time.

**Windows quick start:** double-click **`setup_windows.bat`** (creates the virtual environment, installs everything,
creates the database and downloads the models), then **`run_windows.bat`** to start FindIT. The manual steps are
below.

```bash
git clone <your-repo-url> findit
cd findit
python -m venv venv
```

Activate the virtual environment. On Windows (PowerShell):

```bash
venv\Scripts\activate
```

On macOS/Linux:

```bash
source venv/bin/activate
```

Install the dependencies (this also installs the CPU version of PyTorch):

```bash
pip install -r requirements.txt
```

## 9. Environment setup

Copy the example file and edit it:

```bash
copy .env.example .env
```

(`cp .env.example .env` on macOS/Linux.) If you don't set `SECRET_KEY`, FindIT generates a random one on first start and keeps it in `instance/secret_key`
(not committed to git). To set your own instead, generate one with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

| Variable | Default | Meaning |
|----------|---------|---------|
| `SECRET_KEY` | auto-generated in `instance/secret_key` | signs sessions and CSRF tokens |
| `DATABASE_URL` | `sqlite:///findit.db` | stored in `instance/` |
| `ALLOWED_EMAIL_DOMAIN` | empty | e.g. `college.edu` to restrict registration |
| `FINDIT_TEXT_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | text model |
| `FINDIT_IMAGE_MODEL` | `clip-ViT-B-32` | image model, or `none` |
| `FINDIT_OCR` | `easyocr` | text reading on photos, or `none` |
| `FINDIT_DISABLE_MODELS` | `0` | `1` = never load pretrained models |
| `MAX_UPLOAD_MB` | `5` | photo size limit |

Download the AI models once (optional; otherwise this happens on first use):

```bash
flask download-models
```

## 10. Running the application

```bash
flask init-db
flask seed-demo
python run.py
```

Open **http://127.0.0.1:5000**. `seed-demo` is optional: it creates demo accounts and reports.

| Demo account | Password |
|--------------|----------|
| `aarav@college.edu`, `priya@college.edu`, `rahul@college.edu` (students) | `Student123` |
| `admin@college.edu` (admin, log in at `/admin/login`) | `Admin12345` |

Other commands: `flask rematch` (re-run matching for all open reports), `flask reset-db` (delete everything).

**Starting a demo from zero.** `flask clear-reports` removes every lost and found report, match, alert,
notification and uploaded photo, so the dashboards show 0 and the next reports are numbered from #1 again. Accounts, campus locations and settings are kept, so
you can still log in. Add `--students` to remove the student accounts as well (admins are kept). On Windows,
in PowerShell inside the FindIT folder, with FindIT stopped: `.\venv\Scripts\flask clear-reports`

### Sharing FindIT on the internet (Cloudflare quick tunnel)

FindIT keeps running on your laptop (full AI, data stays in `instance/`); a free Cloudflare tunnel gives a temporary
**https** link that forwards visitors to it. No Cloudflare account is needed.

1. Install the tunnel program once (PowerShell): `winget install --id Cloudflare.cloudflared`, then open a new window.
2. Give the admin your own password (the demo one is printed above):
   `.\venv\Scripts\flask create-admin --email admin@college.edu`
3. Double-click **`run_windows_public.bat`**. It checks that no admin uses the demo password, starts FindIT with
   debug mode **off** on the Waitress server, and opens a second window, "FindIT public link", showing a link ending
   in `.trycloudflare.com`. Share that link.
4. To go offline, close both windows.

Limits: the link only works while the laptop is on and both windows are open, and it is **new every time** (a fixed
link needs a Cloudflare account and your own domain). Anyone with the link can register, and the demo students'
password is public, so delete or change demo accounts before sharing widely. Get your college's permission before
real students' names, photos and ID cards go online. Never point a tunnel at `run_windows.bat`: it runs in debug
mode, whose error page would let visitors run commands on your laptop.

## 11. Creating an admin account

```bash
flask create-admin
```

You will be asked for the e-mail, name and password (min. 8 characters with letters and numbers). An existing
student account with that e-mail is promoted to admin. Admins log in at **/admin/login**.

## 12. Testing the AI matching engine

Run the whole test suite (in-memory database, works offline in fallback mode):

```bash
python -m pytest
```

With a coverage report:

```bash
python -m pytest --cov=findit --cov-report=term-missing
```

Run only the engine tests:

```bash
python -m pytest tests/test_matching_engine.py -v
```

See the engine's scores and explanations for the sample reports in `sample_data/sample_reports.json`:

```bash
python scripts/demo_matching.py
```

Add `--fallback` to compare with the non-pretrained backends.

**Rehearse with your own photos:** put photos in a folder named like `bottle_1.jpg`, `bottle_2.jpg`,
`earbuds_1.jpg` (same prefix = same object) and run `python scripts/photo_similarity.py <folder>`. It shows CLIP's
category guess and colour for each photo, and whether same-object pairs score higher than different-object pairs.

### Measured with the pretrained models

| Pair (demo data) | Score |
|------------------|------:|
| Wireless earbuds ↔ Bluetooth earphones | 92 % high |
| Steel water bottle ↔ Water bottle | 99.7 % high |
| Scientific calculator ↔ Calculator (no photo on one side) | 94 % high |
| Best *wrong* pair (bottle ↔ earphones) | 39 % low |
| Student ID card ↔ anything (app demo data, no card found yet) | ≤ 35 %, stays active with an alert |
| Priya's ID card ↔ found card with her name and USN (photo, real OCR) | 100 % high |
| Priya's ID card ↔ found card with another student's name and USN | 30 % low |

Text, *"Black wireless earbuds inside a small charging case"* vs *"Black Bluetooth earphones with a storage box"*:
raw cosine 0.68 (water bottle 0.24, calculator −0.01). `tests/test_model_paths.py::test_real_models_if_available`
runs the real Sentence-Transformer when it is downloaded (it is skipped otherwise).

| Test file | Covers |
|-----------|--------|
| `test_auth.py` | registration, login, admin login, disabled users, admin route protection, CSRF, open redirect, `create-admin` |
| `test_reports.py` | lost/found reporting, photo upload validation, colour detection, AI analysis endpoint, privacy of reports and photos, community alert creation |
| `test_matching_engine.py` | text similarity, image similarity, missing images, different descriptions, each component, weights/thresholds, duplicate scoring, model-load fallback |
| `test_workflows.py` | automatic matching, notifications, duplicate-match prevention, claim → recovery, rejection, sightings, duplicate flagging, admin tools |
| `test_ocr.py` | OCR word matching and look-alike characters, ID-card rules, privacy of the read text, ID-card hint, admin status, database upgrade, real EasyOCR (if installed) |
| `test_model_paths.py` | CLIP zero-shot category suggestion (fake model), zero-effort found report, demo seeding, real model (if available) |

**Preparing for the viva:** [`docs/VIVA_GUIDE.md`](docs/VIVA_GUIDE.md) explains the algorithm with a fully worked
example, the code path of a submission, likely questions with answers, and a five-minute demo script.

## 13. Known limitations

- Scores are heuristic similarity scores, not probabilities; thresholds may need tuning for your campus.
- Photos only show what an item looks like. Two identical black earbud cases look the same to the AI, so
  ownership must be proven in the claim step.
- OCR reads clear printed text well; blurry photos, handwriting and tiny serial numbers are often misread, and an
  unreadable photo simply adds no evidence. A name that matches is strong evidence, not proof.
- The handcrafted image fallback is fooled by objects of similar colour and shape, and suggests no categories.
- Location similarity only knows zones: two places in the same zone count as equally near, however far apart
  they really are, and neighbouring places in different zones score 0. Admins should group places sensibly.
- Matching runs synchronously when a report is submitted: fine for thousands of reports, not for very large scale.
- No e-mail/SMS notifications (in-app only) and no database migrations (reset the DB after changing models).
- The first photo analysis after starting the server is slow while the model loads (5–30 s).
- CLIP is unsure about some objects (e.g. small earbud cases, plain ID cards). Below 40 % confidence it shows its
  guesses instead of filling in the category.
- Hidden-detail detection only knows the options in its lists (13 characters, 10 car logos, 8 tag colours) and was
  calibrated on key photos; other items need ≥ 80 % and a few blue or black items were mistaken for Doraemon or
  Venom at 60–75 %. A wrong detail can make a real owner fail; the finder still decides after 3 attempts.
- Someone who guesses a popular detail ("Spider-Man keychain") on many items can occasionally be verified by luck.
  The daily limit and the finder's final decision are the safety net.
- Photo attributes describe what an item looks like and can be wrong (e.g. a fitness band called a smartwatch,
  clear plastic that looks like glass, which is why glass is not offered); the student checks them before saving.
- Only found-item photos are blurred; a lost-item photo the owner uploads is shown to matched finders as it is.
- Photo search ranks by looks: identical-looking items (two black JBL cases) rank equally, and the ranking order
  itself gives a hint about which hidden photo resembles yours. The labels are coarse and the description check is
  still needed to see anything. The 81 % figure is from re-cropped copies of the same photo, not true re-photographs.
- A 4-digit handover code only protects the moment of handover (5 tries); it is not a password. If an owner shares
  it in a chat message, anyone reading it could use it.
- Hugging Face limits anonymous downloads per IP address; on a shared college network, `flask download-models` may
  be throttled (setting an `HF_TOKEN` from a free Hugging Face account avoids this).

## 14. Future enhancements

- E-mail / push notifications and a weekly digest of community alerts.
- Interactive campus map for picking locations.
- More OCR languages (EasyOCR supports Hindi, Kannada, Tamil… via `languages=`).
- Let the finder ask the claimant a question of their own; more detail groups (phone-case prints, bag brands).
- Learn weights from confirmed recoveries (logistic regression on component scores).
- A vector index (e.g. FAISS) for very large deployments; background job queue for matching.
- QR return tags for belongings; a QR version of the handover code; Alembic migrations; a multilingual text model.

## 15. Development workflow (ruflo / SPARC)

The repository was initialised with `npx ruflo@latest init --minimal`: `.antigravity/`, `.antigravity-flow/`, `.mcp.json`
and `CLAUDE.md`. New features follow the SPARC phases with quality gates; see `CLAUDE.md` and `docs/sparc/`.
Using ruflo is optional; the app itself does not depend on it.
