# SPARC Phase 1 — Specification

Feature: **FindIT – AI-Powered Campus Lost and Found Recovery System**
Methodology: [ruflo-sparc](https://github.com/ruvnet/ruflo/tree/main/plugins/ruflo-sparc) (Specification → Pseudocode → Architecture → Refinement → Completion)

## 1. Problem

Students lose ID cards, earphones, bottles, books, calculators, wallets, keys, bags and watches. Today these are
posted in WhatsApp groups, so reports get lost in the scroll, there is no matching, and contact details are
exposed. FindIT gives a single place to report lost and found items, and an AI engine that automatically pairs them.

## 2. Actors

| Actor | Goal |
|-------|------|
| Student (owner) | Report a lost item, get notified of matches, claim and recover it |
| Student (finder) | Report a found item with minimum effort, hand it back safely |
| Student (community) | See anonymous alerts, report sightings |
| Admin | Moderate reports, verify found items, manage users/locations, tune matching, see statistics |

## 3. Acceptance criteria

Each criterion has an ID used in tests (`tests/`) and in the traceability matrix (`05-completion.md`).

### Authentication & access (AUTH)
- **AUTH-1** A student can register with name, e-mail and a password (≥ 8 chars, letters + digits); duplicate e-mails are rejected.
- **AUTH-2** Passwords are stored only as Werkzeug hashes.
- **AUTH-3** Students and admins log in on separate pages; a student cannot log in through the admin login.
- **AUTH-4** Every state-changing request is a POST protected by a CSRF token.
- **AUTH-5** Students cannot open admin pages (HTTP 403) and cannot view or modify other students' reports (403/404).
- **AUTH-6** Disabled accounts cannot log in.

### Lost-item reporting (LOST)
- **LOST-1** Form fields: name, category, optional photo, description, colour, optional brand, last-seen location, approximate date/time, optional private identifying details.
- **LOST-2** A report can be submitted without a photo.
- **LOST-3** On submit: save → build searchable text → compute embeddings → match against open found reports → show matches.
- **LOST-4** With no match the report stays **Active**; it is never auto-closed.
- **LOST-5** An anonymous community alert is created (opt-out checkbox).

### Found-item reporting (FOUND)
- **FOUND-1** Minimum input: photo + location (+ time, defaulted to now). Description is optional.
- **FOUND-2** When a photo is uploaded the image model suggests a category, detects the main colour and generates a basic description; the user can edit all of them before saving.
- **FOUND-3** Without a photo, the user must give a category and a short description or name.
- **FOUND-4** Saving a found report triggers matching against **all active lost reports**.
- **FOUND-5** The UI never claims the model can identify ownership or serial numbers.

### AI matching engine (MATCH)
- **MATCH-1** `matching_engine.py` is independent of Flask and the database.
- **MATCH-2** Text similarity uses Sentence-Transformer embeddings + cosine similarity; paraphrases ("wireless earbuds in a charging case" vs "Bluetooth earphones with a storage box") score meaningfully higher than unrelated items.
- **MATCH-3** Image similarity uses a pretrained image-embedding model + cosine similarity.
- **MATCH-4** Colour, category, location (distance on a campus grid) and time (lost→found interval) similarities are computed.
- **MATCH-5** Weighted score with default weights text 35 / image 30 / colour 10 / category 10 / location 10 / time 5; weights are admin-configurable.
- **MATCH-6** Missing components (no photo, no colour, unknown location, category "other") are excluded and remaining weights re-normalised.
- **MATCH-7** Levels: ≥ 80 high, 60–79 possible, < 60 low; thresholds admin-configurable.
- **MATCH-8** Every score comes with human-readable reasons.
- **MATCH-9** Match results are stored; one row per (lost, found) pair — re-running never duplicates.
- **MATCH-10** A user's own lost and found reports are never matched with each other.
- **MATCH-11** If a pretrained model cannot be loaded, the app keeps working with a documented fallback (TF-IDF text, handcrafted image features) and shows which backend is active.
- **MATCH-12** No hard-coded scores and no LLM API.

### Notifications & claim workflow (NOTIF)
- **NOTIF-1** A high match notifies both the owner and the finder with score and reasons; a possible match notifies the owner.
- **NOTIF-2** Re-running matching does not re-send the same notification.
- **NOTIF-3** The match page shows both photos side by side (when available), the score, component bars and reasons.
- **NOTIF-4** Claim workflow: owner sends proof → finder accepts/rejects → in-app messages → owner confirms recovery.
- **NOTIF-5** No e-mail addresses or phone numbers are shown to the other party; owner/finder are shown by role.

### Community alerts (ALERT)
- **ALERT-1** Alerts show category, approximate location, date and a sanitised description; never the owner's name, private identifying details, e-mails or phone numbers.
- **ALERT-2** Other students can report a sighting without claiming the item; the owner is notified anonymously.
- **ALERT-3** "I found this" opens the found form pre-filled from the alert; matching then runs automatically.
- **ALERT-4** Alerts are deactivated when the lost report is recovered or closed.

### Dashboards (DASH)
- **DASH-1** Student dashboard: totals (lost, found, matches, recovered, active), sections My Lost / My Found / Matches / Alerts / Notifications, status labels Active / Potential Match / Under Verification / Recovered / Closed.
- **DASH-2** Admin dashboard: students, lost, found, potential matches, recovered, unverified, recent activity, and Chart.js charts (lost vs found per month, top categories, recovery/status breakdown).
- **DASH-3** Admin can verify, flag, clear, close and reopen reports; dismiss/close matches; enable/disable users; add/edit/hide locations; edit weights and thresholds; re-run matching.
- **DASH-4** Near-identical reports of the same type are flagged for admin review as possible duplicates.

### Security (SEC)
- **SEC-1** Uploads: extension whitelist, Pillow content check, size limit, random file names, re-encoded to JPEG (EXIF stripped).
- **SEC-2** Photos are served only to the reporter, admins and the other party of a match.
- **SEC-3** Secrets come from environment variables (`.env`), never from code.
- **SEC-4** Server-side validation for every form; open-redirects prevented.

## 4. Constraints
- Python + Flask, SQLite + SQLAlchemy, Flask-Login, Flask-WTF, Bootstrap 5, Chart.js.
- Must run on an ordinary Windows laptop (CPU only, ~8 GB RAM). No Docker/microservices/cloud.
- Code readable by a 3rd-semester CSE student: plain functions/classes, comments explaining *why*.
- AI runs locally; models download once from Hugging Face then are cached.

## 5. Edge cases
| Case | Expected behaviour |
|------|--------------------|
| No photo on one or both sides | image component skipped, weights re-normalised |
| Model download fails / offline | fallback backend, warning in log and admin dashboard |
| Found time long before lost time | time score 0 with explicit reason |
| Category "other" | category component skipped |
| Same user posts lost + found | never matched |
| Match re-run after settings change | existing row updated, no duplicate row, no duplicate notification |
| Upload is not really an image / too big / wrong extension | rejected with a clear message |
| Owner's lost report already recovered | removed from candidate pool; alert deactivated; other matches dismissed |
| Finder rejects a claim | report returns to Active/Potential Match; matching continues |

## Gate 1 check
| Criterion | Result |
|-----------|--------|
| ≥ 3 acceptance criteria | ✅ 44 criteria across 9 groups |
| Constraints listed | ✅ section 4 |
| Edge cases listed | ✅ section 5 |

**Gate 1: PASSED** → advance to Pseudocode.
