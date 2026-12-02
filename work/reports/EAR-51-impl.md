# EAR-51 implementation report (fix round 2; fix round 1 text kept below)

Fix round 2 is report-only: the `## New sources` section is added and the changed-tests line corrected. No code, test, config or doc changed.

Status: DONE
Summary: `sync_topics` no longer collides on topic names (disabled holder, re-key, swap), and any
database error in `sources sync` now exits 2 with one line. The `docs/source-terms.md` header
names NASA as the one candidate EAR-51 added.

Files changed:
- src/earbrief/topics.py (changed): `_FREE_NAMES` renames, before the upserts, any row holding a name the file gives to another key; the upsert then writes the right names. Idempotent.
- src/earbrief/sources.py (changed): `_sync` catches `SQLAlchemyError` (after `OperationalError`, which stays exit 1), prints one line, returns 2; the transaction rolls back so nothing changes.
- tests/test_topics.py (changed): added re-key under a disabled topic's name, name swap, and DB error -> exit 2 one line.
- docs/source-terms.md (changed): header says NASA, a candidate, was added to the allowlist in EAR-51.

Done when (Changes section):
- Name collisions handled: test_a_rekeyed_topic_can_keep_the_name_a_disabled_topic_held, test_two_topics_can_swap_names
- DB error in sync -> exit 2, one line, no traceback: test_a_database_error_in_the_topics_sync_exits_two_with_one_line (the morning run already catches every exception: unchanged)
- Header updated, existing test phrases kept: test_source_terms.py passes

Tests: from fix round 1, scripts/test.sh, last line `== all checks passed`. No suite run was made in fix round 2 (report-only).
Migrations: none
Paid calls: none
Tests whose expected result changed (tests/test_source_terms.py, accepted in the brief's test-round-1 change):
- test_no_candidate_yet_is_exact_and_only_for_espn_nba: NPR Science's row now reads "no candidate yet", so the pinned set is exactly ESPN NBA and NPR Science.
- test_method_matches_the_rows: now checks the new table, which includes NASA and FDA press releases.
Deviations from the brief: a dropped (disabled) topic whose name is reused has its stored name replaced by "(freed) <key>"; it takes its file name back if it returns.
Questions for the orchestrator: none

## New sources

Run once this round: `uv run python -m earbrief.sources check --max-age-days 14` (no paid call).
Result lines:
- `NASA                            ok      10 items  newest 0.1d ago` - primary, proposed 0.90 (approved by Peter 2026-12-02)
- `FDA press releases              ok      20 items  newest 9.1d ago` - primary, proposed 0.90 (approved by Peter 2026-12-02)

Summary line: `36 of 37 enabled sources ok`. The one failure, `Formula 1  FAIL  no dated entries`, is an existing source EAR-51 did not touch; I did not change it. Flagged for the orchestrator.

## Fix round 2

Status: DONE. Added the `## New sources` section and corrected the changed-tests line. Last suite line is from fix round 1 (`== all checks passed`); no suite run this round.
