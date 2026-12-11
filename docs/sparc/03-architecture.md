# SPARC Phase 3 — Architecture

## 3.1 Layers and dependency rule

```
templates/ static/            (Jinja2 + Bootstrap 5 + Chart.js + small app.js)
        │
blueprints  auth · main · reports · matches · community · admin      ← HTTP only: forms, permissions, redirects
        │   (blueprints never import each other)
services    matching_service · lifecycle · alerts · notifications · uploads · settings · queries
        │
models.py  (SQLAlchemy)                     ai/  text_processing · image_processing · matching_engine
        │                                        (no Flask, no database — plain Python + NumPy/sklearn/Pillow/torch)
SQLite (instance/findit.db)                 Hugging Face cache (models downloaded once)
```

Allowed imports point **downwards only**. `ai/` imports nothing from the app, which makes the engine testable and
reusable on its own (MATCH-1). Verified: `grep "from ..(main|reports|matches|community|admin|auth)."` → none.

## 3.2 Folder layout

```
config.py              Config / TestConfig (env vars, defaults for weights & thresholds)
run.py                 python run.py → development server
findit/__init__.py     create_app(): extensions, blueprints, error pages, AI encoders, DB init
findit/models.py       11 tables (below)
findit/forms.py        Flask-WTF forms with server-side validation
findit/decorators.py   admin_required / student_required
findit/cli.py          flask init-db | reset-db | create-admin | seed-demo | download-models | rematch
findit/seed.py         create tables + default campus locations
findit/demo_data.py    demo users/reports with drawn photos
findit/ai/…            the AI layer
findit/services/…      business logic
findit/<blueprint>/routes.py
tests/                 pytest suite
scripts/demo_matching.py   run the engine on sample_data/ without the web app
```

## 3.3 Data model

| Table | Key columns | Relations / indexes |
|-------|-------------|---------------------|
| users | email (unique), password_hash, role, is_enabled | 1-N lost_items, found_items, notifications |
| campus_locations | name (unique), zone, map_x, map_y, is_active | referenced by reports, alerts, sightings |
| lost_items | item_name, category, description, colour, brand, lost_at, identifying_marks (private), image_filename, status, search_text, text/image embedding (+model id), needs_review, duplicate_of_id | FK user, location; idx category, status, lost_at |
| found_items | same + found_at, handover_point, is_verified, ai_suggested_category, ai_confidence, ai_description, source_alert_id | FK user, verifier, location, alert |
| matches | lost_item_id, found_item_id, score, level, 6 component scores, reasons_json, engine_info, status, claim_message | **UNIQUE(lost_item_id, found_item_id)**; idx score, status |
| match_messages | match_id, sender_id, body | in-app owner↔finder chat |
| notifications | user_id, kind, title, message, link, is_read | idx (user_id, is_read) |
| community_alerts | lost_item_id (unique), title, message, category, location_id, is_active | 1-N sightings |
| sightings | alert_id, reporter_id, location_id, seen_at, note | |
| system_settings | key, value_json | admin-edited weights/thresholds |
| activity_logs | user_id, action, details | admin "recent activity" |

All tables have `created_at`/`updated_at` (where meaningful). Embeddings are cached as float32 bytes together with
the id of the model that produced them, so a model change triggers recomputation instead of comparing vectors from
different spaces.

## 3.4 Typed contracts (AI layer)

```python
ItemFeatures(report_id: int, kind: "lost"|"found", text: str, category: str|None, colour: str|None,
             location: LocationInfo|None, event_time: datetime|None,
             text_embedding: ndarray|None, image_embedding: ndarray|None, image_embedding_model: str|None)
MatchConfig(weights: dict[str, float], high_threshold, possible_threshold, location_max_distance_m,
            time_window_days, time_grace_hours)
MatchResult(lost_id, found_id, score: float 0-100, level: str, components: dict[str, float|None],
            used_weights: dict[str, float], reasons: list[dict], engine_info: str)
MatchingEngine.match(query: ItemFeatures, candidates: list[ItemFeatures]) -> list[MatchResult]
MatchingEngine.score_pair(lost, found) -> MatchResult
TextEncoder.similarities(query_text, texts, query_vec=None, candidate_vecs=None) -> (list[float], backend)
ImageEncoder.embed(path|PIL.Image) -> ndarray ; suggest_categories(path) -> list[(category, prob, prompt)]
detect_dominant_colour(path|PIL.Image) -> str|None
```

## 3.5 HTTP routes

| Area | Routes |
|------|--------|
| main | `/` landing · `/dashboard` · `/notifications` (+ `/<id>/open`, `/read-all`) · `/uploads/<file>` (permission-checked) |
| auth | `/register` · `/login` · `/admin/login` · `/logout` (POST) |
| reports | `/lost/new` · `/found/new[?alert=id]` · `/api/analyze-image` (POST, AJAX) · `/my-reports` · `/lost/<id>` · `/found/<id>` · POST `/lost/<id>/recovered` · `/found/<id>/returned` · `/<kind>/<id>/close` · `/<kind>/<id>/rematch` · `/<kind>/<id>/delete-photo` |
| matches | `/matches/` · `/matches/<id>` · POST `claim` · `respond` · `message` · `dismiss` · `complete` |
| community | `/alerts/` · POST `/alerts/<id>/sighting` |
| admin | `/admin/` · `/admin/reports` · `/admin/reports/<kind>/<id>` (+ POST `action`) · `/admin/matches` (+ POST close) · POST `/admin/rematch` · `/admin/users` (+ toggle) · `/admin/locations` (+ toggle) · `/admin/settings` |

## 3.6 Architecture decisions (ADRs)

**ADR-1 Text model: `all-MiniLM-L6-v2`.** 90 MB, 384-d, fast on CPU, strong on short sentences. Larger models
(`all-mpnet-base-v2`, 420 MB) are ~5× slower for a small gain. Configurable via `FINDIT_TEXT_MODEL`.

**ADR-2 Image model: CLIP ViT-B/32 via sentence-transformers.** One model gives image embeddings *and* zero-shot
category suggestions, and it reuses the sentence-transformers dependency (no extra library). Trade-off: ~600 MB
download and ~1 GB RAM. Laptops that cannot afford it set `FINDIT_IMAGE_MODEL=none` → handcrafted features
(colour histogram + gradient-orientation grid), which compare appearance but cannot recognise object types.

**ADR-3 Graceful fallback instead of hard failure.** Model loading is lazy and wrapped in `try/except`; failures
switch to TF-IDF / handcrafted features and are reported on the admin dashboard. The app is always usable.

**ADR-4 Rescaled cosine + weighted average, not a probability.** Simple and explainable for a student project;
documented as a ranking score (MATCH-5/6/7). Weights and thresholds are editable without code changes.

**ADR-5 Synchronous matching.** Matching runs inside the request that creates a report. With hundreds of reports
and cached embeddings this takes well under a second; no task queue needed.

**ADR-6 `db.create_all()` + init script instead of migrations.** Fewer moving parts for students; documented reset
procedure when models change.

**ADR-7 Privacy by default.** Photos served through a permission check; alerts built only from public fields with
e-mails/phone numbers stripped; finder/owner shown by role; private identifying details used for matching and shown
only to the owner and admins.

**ADR-8 Local naive datetimes.** Users type local times; storing everything in the same local time keeps the time
component correct without time-zone handling.

## Gate 3 check
| Criterion | Result |
|-----------|--------|
| All constraints addressed | ✅ Flask/SQLite/CPU/Windows/no-LLM/student-readable — ADR-1…8 |
| Typed API contracts | ✅ §3.4 (dataclasses with type hints in code) |
| No circular dependencies | ✅ downward-only imports; blueprint helpers moved to `services/queries.py` |

**Gate 3: PASSED** → advance to Refinement (implementation + tests).
