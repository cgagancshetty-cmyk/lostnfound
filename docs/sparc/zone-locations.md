# SPARC record — campus locations by zone (X/Y coordinates removed)

**1 Specification.** Admins found the X/Y map coordinates (metres from the main gate) confusing and the numbers were
invented. ACs: **ZL-1** locations have only name, zone and description; **ZL-2** location similarity is 1 for the
same place, 0.6 for the same zone, 0 for different zones, None when missing; **ZL-3** existing databases lose the old
`map_x` / `map_y` columns and can still save new locations; **ZL-4** the "location distance limit" setting is gone.
Edge cases: places without a zone (score 0 unless the same place); SQLite too old to drop columns (warn, keep running).

**2 Pseudocode.** `location ← 1 if same name, SAME_ZONE_SCORE (0.6) if same non-empty zone, else 0`. Migration:
for each removed column that exists, `ALTER TABLE … DROP COLUMN`, rollback and warn on failure. O(1) per pair.

**3 Architecture.** `LocationInfo(name, zone)`; `MatchConfig` loses `location_max_distance_m`; `CampusLocation` loses
`map_x` / `map_y`; `seed.REMOVED_COLUMNS`. Trade-off (ADR-19): zones are easy to set up and explain, but neighbouring
places in different zones count as far apart. 0.6 keeps "same area" a clear plus without equalling "same place".

**4 Refinement.** Tests: `test_location_similarity` (ZL-2), `test_old_database_loses_map_coordinates` (ZL-3),
admin location and settings forms in `test_workflows.py` (ZL-1, ZL-4). Demo with the real models: earbuds 92 %,
bottle 99.7 %, calculator 94 % (all high), best wrong pair 39 %. Full suite green.

**5 Completion.** README (features, schema, algorithm table, limitations, measured scores), viva guide (location row,
worked example now 92 % / 88 %, new question) and SPARC 01–03 updated.
