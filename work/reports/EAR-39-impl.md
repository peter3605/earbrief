# EAR-39 implementation report

Status: DONE
Summary: Added the `candidate_outcomes` table (0018), reasons returned from eligibility and rank, `earbrief/candidates.py` (write, for_day), the script stage logging once segments are final, and `admin why`.

Files changed:
- migrations/versions/0018_candidate_outcomes.py (new): table, CHECK on outcomes, index; downgrade drops it
- src/earbrief/candidates.py (new): outcome values, entries(), write() under a savepoint, for_day()
- src/earbrief/eligibility.py (changed): `partition()` returns reasons; `eligible()` built on it, unchanged behaviour
- src/earbrief/preferences.py (changed): `excluding_rule()`; `excluded()` uses it
- src/earbrief/rank.py (changed): `select_with_reasons()` returns picks, left_out reasons, all scores; `select()` wraps it, same picks
- src/earbrief/script.py (changed): keeps the first selection, writes the log after `_write`
- src/earbrief/admin.py (changed): `why` subcommand
- tests/test_candidates.py, tests/test_admin.py (new); tests/test_schema.py (changed: constraint and 0018 downgrade/upgrade tests)
- README.md (changed): Stage 5 describes the log and `why`

Done when:
- One row per window story with score and positions: test_a_script_run_logs_one_row_per_story_in_the_window
- Each outcome: pure rank tests (single_source, recently_aired, claim_type, preference_exclude, source_cap, analysis_cap, topic_floor, not_selected, exploration/picked) plus DB test for dropped_grounding
- Re-script same rows: test_rescripting_a_date_writes_the_same_rows
- Listener isolation: test_two_listeners_get_separate_rows..., test_for_day_only_returns_the_asked_listeners_rows
- Write failure: test_a_failure_writing_the_log_is_logged_and_the_episode_stands
- why behaviour: tests/test_admin.py
- Migration: test_migration_0018_downgrades_and_upgrades_again_over_existing_rows
- Selection unchanged: existing rank, bandit, script tests pass unmodified; test_selection_is_the_same_with_or_without_the_reasons
- README, scripts/test.sh: done

Tests: scripts/test.sh, all passed (full suite incl. email worker), 0 skipped, 0 failed
Migrations: 0018: adds candidate_outcomes; downgrade drops it (tested)
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief:
- `preference_exclude` detail is `{"rule": <Rule.describe()>}` because rules have no id.
- Scores for left-out stories use the pool's newest-story recency baseline (as picks do); if the pool is empty, the whole window.
Questions for the orchestrator: none

## Fix round 1

Status: DONE
- `_log_candidates` now builds its rows in a function that `candidates.write` runs inside the savepoint and try (segments read, `entries()`, delete, insert). Test: `test_a_failure_reading_or_building_the_log_is_logged_and_the_episode_stands` (entries raises; episode `scripted`, warning logged, no rows).
- The warning names the listener and the date; asserted in both failure tests.
- New outcome `dropped_script` (migration 0018 CHECK, `candidates.OUTCOMES`, README). `ScriptReport.grounding_failed` collects ids that failed grounding in `_ground`; sent-but-not-aired stories not in it are `dropped_script`. Tests: `test_a_story_the_model_left_out_or_validation_dropped_is_dropped_script` (both cases), `test_entries_mark_...`.
- `source_cap`/`analysis_cap` are recorded in the selection loop when the cap blocked a story that outranked the pick; a pick displaced by exploration is `not_selected`. Tests: `test_a_story_that_would_not_have_made_the_cut_anyway_is_not_source_cap`, `test_a_source_cap_is_recorded_when_the_story_outranked_the_pick`, `test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap`.
- Selection unchanged; existing rank, bandit, script tests pass unmodified.

Tests: `FRESH_DB=1 scripts/test.sh` (needed: 0018 changed after it was applied), all checks passed, 0 failed.
Migrations: 0018 edited in place (adds `dropped_script` to the CHECK); downgrade still a DROP, tested.
Paid calls: none
Tests whose expected result changed: `test_entries_mark_an_aired_exploration_a_dropped_pick_and_the_rest` gained `grounding_failed` and a fifth story (the brief adds the outcome).
Deviations: `ScriptReport` gained a `grounding_failed` field (not in the brief) to tell grounding drops from validation drops.
