# SPARC Phase 5 — Completion

## 5.1 Traceability matrix

| AC | Implemented in | Verified by |
|----|----------------|-------------|
| AUTH-1 | `auth/routes.py`, `forms.RegistrationForm` | `test_auth::test_register_and_login`, `test_register_rejects_duplicate_email_and_weak_password`, `test_register_enforces_email_domain` |
| AUTH-2 | `models.User.set_password` | `test_auth::test_register_and_login` |
| AUTH-3 | `/login`, `/admin/login` | `test_auth::test_student_cannot_use_admin_login`, `test_admin_can_open_admin_pages` |
| AUTH-4 | `CSRFProtect`, POST-only actions | `test_auth::test_csrf_enforced_when_enabled`, `test_logout_requires_post_and_logs_out` |
| AUTH-5 | `decorators.py`, `_get_own`, `_get_match` | `test_auth::test_admin_pages_forbidden_for_students`, `test_reports::test_users_cannot_access_other_users_reports_or_photos`, `test_workflows::test_strangers_cannot_see_match` |
| AUTH-6 | `User.is_active`, login check | `test_auth::test_disabled_account_cannot_log_in` |
| LOST-1..3 | `reports.report_lost`, `matching_service.prepare_report` | `test_reports::test_report_lost_without_photo_stays_active`, `test_report_lost_with_photo_detects_colour`, `test_lost_form_validation` |
| LOST-4 | status untouched without matches | `test_reports::test_report_lost_without_photo_stays_active` |
| LOST-5 | `services/alerts.py` | `test_reports::test_community_alert_created_for_lost_report` |
| FOUND-1..3 | `reports.report_found`, `FoundItemForm.validate` | `test_reports::test_report_found_with_photo_only_minimum_fields`, `test_report_found_without_photo_needs_category` |
| FOUND-2 | `analyse_photo`, `/api/analyze-image`, `app.js` | `test_reports::test_analyze_image_endpoint`, `test_model_paths::test_zero_effort_found_report_uses_ai_category` |
| FOUND-4 | `run_matching` after save | `test_workflows::test_found_report_automatically_matches_active_lost_report` |
| FOUND-5 | form copy + README limitations | manual review |
| MATCH-1 | `findit/ai/*` | `test_matching_engine::test_engine_module_has_no_flask_or_db_imports` |
| MATCH-2 | `text_processing.TextEncoder` | `test_text_similarity_ranks_paraphrase_above_unrelated`, `test_semantic_backend_uses_cached_embeddings`, `test_real_models_if_available` |
| MATCH-3 | `image_processing.ImageEncoder` | `test_image_similarity_same_object_higher_than_different_object`, `test_image_component_used_when_both_photos_present` |
| MATCH-4 | component functions | `test_colour_similarity`, `test_category_similarity`, `test_location_similarity`, `test_time_similarity` |
| MATCH-5, 7 | `MatchConfig`, admin settings | `test_weights_and_thresholds_are_configurable`, `test_workflows::test_admin_users_locations_settings` |
| MATCH-6 | `MatchingEngine.combine` | `test_missing_image_redistributes_weights`, `test_workflows::test_matching_without_photos_still_works` |
| MATCH-8 | `explain()` | `test_paraphrase_with_matching_context_is_high`, `test_found_before_lost_reason` |
| MATCH-9 | `UniqueConstraint`, upsert | `test_workflows::test_high_match_notifies_owner_and_finder_once`, `test_duplicate_match_rows_prevented_by_unique_constraint` |
| MATCH-10 | `_candidates_for` | `test_reports::test_own_lost_and_found_never_matched` |
| MATCH-11 | lazy loaders with fallback | `test_text_encoder_falls_back_when_model_cannot_load`, `test_image_encoder_falls_back_when_model_cannot_load` |
| MATCH-12 | no constants in scoring; no LLM API | code review, `scripts/demo_matching.py` |
| NOTIF-1, 2 | `_notify_match` | `test_workflows::test_high_match_notifies_owner_and_finder_once`, `test_notifications_page_and_mark_read` |
| NOTIF-3 | `matches/detail.html` | Playwright screenshot `06-match-detail` |
| NOTIF-4 | `services/lifecycle.py`, `matches/routes.py` | `test_full_claim_and_recovery_workflow`, `test_rejected_claim_returns_reports_to_open_state`, `test_dismiss_match` |
| NOTIF-5 | role labels in templates | `test_full_claim_and_recovery_workflow` (asserts names/e-mails absent), Playwright privacy check |
| ALERT-1 | `sanitise_public_text`, `build_alert_text` | `test_reports::test_community_alert_created_for_lost_report` |
| ALERT-2, 3 | `community/routes.py`, `?alert=` prefill | `test_workflows::test_community_alert_sighting_and_found_from_alert` |
| ALERT-4 | `deactivate_alert` | `test_full_claim_and_recovery_workflow`, `test_withdraw_and_rematch_and_delete_photo` |
| DASH-1 | `main.dashboard` | `test_reports::test_my_reports_and_dashboard` |
| DASH-2, 3 | `admin/routes.py` | `test_workflows::test_admin_dashboard_and_report_actions`, `test_admin_close_match_and_rematch`, `test_admin_users_locations_settings` |
| DASH-4 | `check_duplicates` | `test_workflows::test_duplicate_report_flagged_for_admin`, `test_matching_engine::test_duplicate_scores_same_type` |
| SEC-1 | `services/uploads.py` | `test_reports::test_upload_validation`, `test_upload_too_large` |
| SEC-2 | `main.can_view_photo` | `test_reports::test_users_cannot_access_other_users_reports_or_photos` |
| SEC-3 | `config.py`, `.env.example` | code review |
| SEC-4 | forms, `_safe_next` | `test_auth::test_open_redirect_blocked`, form-validation tests |

## 5.2 Deployment / hand-over checklist

- [x] `requirements.txt` with version ranges; `.env.example` documents every variable
- [x] `flask init-db`, `flask create-admin`, `flask seed-demo`, `flask download-models`, `flask rematch`
- [x] `python run.py` starts the server on http://127.0.0.1:5000 (verified)
- [x] Static libraries vendored, so the UI works without internet
- [x] README: introduction, problem, objectives, features, architecture, stack, schema, algorithm, install, env, run, admin, testing, limitations, future work
- [x] Tests green (73 passed, none skipped), coverage 94 %
- [x] Pretrained models downloaded and verified (MiniLM + CLIP), end-to-end browser run with them active
- [x] `SECRET_KEY` generated per installation automatically
- [x] `setup_windows.bat` / `run_windows.bat`, `scripts/photo_similarity.py`, `docs/VIVA_GUIDE.md`
- [ ] Run `setup_windows.bat` on the student's Windows laptop (could not be done from the build environment)
- [ ] Rehearse with real photos of real objects using `scripts/photo_similarity.py`

## Gate 5 check
| Criterion | Result |
|-----------|--------|
| All tests green | ✅ |
| Docs complete | ✅ README + docs/sparc |
| Deployment checklist verified | ✅ except the two items that need the student's own laptop and objects |

**Gate 5: PASSED.**
