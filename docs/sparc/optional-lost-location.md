# SPARC record — location optional for lost items

**1 Specification.** A student may lose something without knowing where. ACs: **OL-1** the lost form accepts
"Not sure – somewhere on campus" (no location); **OL-2** matching still works, with the location component left out
and weights re-normalised; **OL-3** the match reasons say the location was left out; **OL-4** the community alert
says "missing on campus" and pages show "Somewhere on campus (not sure where)". Found reports and sightings still
need a place (the finder knows where they are standing). Edge case: a free-text location detail without a place is
shown instead of the "not sure" text.

**2 Pseudocode.** `lost.location_id ← None if choice == 0`; engine: `location_similarity(None, x) → None` (already
existing) → component skipped; `explain`: if lost has no location → neutral reason.

**3 Architecture.** No schema change (`location_id` was already nullable). `location_choices(placeholder_label=…)`,
`LostItemForm.location_id` optional, `ReportMixin.location_name` fallback, one neutral reason in `explain`.

**4 Refinement.** `test_lost_report_without_location_still_matches` covers OL-1 to OL-4 (score stays high without
location). Full suite green (110 tests).

**5 Completion.** README (features, missing-data note) and viva guide (new question) updated.
