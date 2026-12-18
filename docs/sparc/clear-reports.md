# Feature: start a demo from zero (`flask clear-reports`)

Small maintenance command, recorded in one file.

## 1 Specification
- **AC-1** After `flask clear-reports`, lost reports, found reports, matches, community alerts and notifications all count 0.
- **AC-2** Accounts, campus locations and settings are kept, so the demo can start straight away.
- **AC-3** The command asks for confirmation first (`--yes` skips it); answering "no" deletes nothing.
- **AC-4** Uploaded photos of the removed reports are deleted from the uploads folder.
- **AC-6** The first report made after the reset is lost #1 / found #1, and its match is #1.
- **AC-5** `--students` also removes student accounts; admin accounts always stay.
- Constraints: no new dependency; logic in `findit/services/reset.py`, the CLI only calls it.
- Edge cases: an empty database (all counts 0, no error); photo files already missing (ignored).

## 2 Pseudocode
collect photo names of all reports → clear self-references (duplicate_of, source_alert) →
delete children before parents: messages, ownership checks, matches, sightings, alerts, found, lost,
notifications, activity log → optionally delete non-admin users → commit → delete photo files. O(n) rows.

## 3 Architecture
`services/reset.py: clear_reports(remove_students=False) -> dict[label, count]`; `cli.py` adds `clear-reports`.
No route: deleting everything stays a deliberate command-line action.

## 4 Refinement / 5 Completion
`tests/test_model_paths.py::test_clear_reports_starts_demo_from_zero` covers AC-1 to AC-6.
Also run on a copy of a used demo database: 8 lost, 7 found, 7 matches and 12 photos removed, 5 accounts kept.
