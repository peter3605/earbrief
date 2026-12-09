# EAR-39 test report (re-test after fix round 1)

Status: PASS
Suite: FRESH_DB=1 scripts/test.sh, 1100 passed, 0 skipped, 0 failed (18 deselected live tests; email Worker 15/15). Before my tests: 1097 passed.

Changes (fix round 1):
- Segments read, entries() and write all under one guarded savepoint: proven by test_a_failure_reading_or_building_the_log_is_logged_and_the_episode_stands (entries raises; episode `scripted`, no rows). Fails if build() is called outside write() (mutation checked).
- Warning names listener and date: asserted in both failure tests; both fail if "listener %d" is dropped from the message (mutation checked).
- `dropped_script` (CHECK, OUTCOMES, README): test_a_story_the_model_left_out_or_validation_dropped_is_dropped_script (both cases) and test_entries_mark_...; both fail if every tried-not-aired story is `dropped_grounding` (mutation checked). The CHECK accepts it, or the DB test would have no rows.
- Caps recorded at the moment they skip: test_a_story_that_would_not_have_made_the_cut_anyway_is_not_source_cap fails under end-of-selection labelling (mutation checked); test_a_source_cap_is_recorded_when_the_story_outranked_the_pick covers the positive case. Exploration displacement: proven by my test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap (see Notes).
- Selection unchanged: test_rank, test_bandit and test_script are untouched in the diff and pass; test_selection_is_the_same_with_or_without_the_reasons.

Done when (original):
- One row per window story, scored, with positions: test_a_script_run_logs_one_row_per_story_in_the_window, test_a_script_run_logs_exploration_picks_with_their_positions_and_scores
- Each outcome: the pure select_with_reasons tests per outcome, plus the DB tests for recently_aired, dropped_grounding and dropped_script
- Re-script gives the same rows: test_rescripting_a_date_writes_the_same_rows plus the two re-script tests from round 0
- Listener isolation: test_two_listeners_get_separate_rows_and_a_rule_shapes_only_its_owners, test_for_day_only_returns_the_asked_listeners_rows, test_the_guest_listeners_run_leaves_the_primary_rows_untouched
- Log failure, episode commits: both failure tests (savepoint keeps the earlier rows)
- `why`: the 5 tests in tests/test_admin.py, plus test_grep_treats_like_wildcards_as_text
- Migration with rows, downgrade, upgrade: test_migration_0018_downgrades_and_upgrades_again_over_existing_rows (run on a fresh database)
- README Stage 5: read; covers dropped_script, cap timing, `why` and the test command
- scripts/test.sh passes: yes, twice with FRESH_DB=1

Tests added:
- tests/test_candidates.py: a Formula 1 pick at the source cap displaced by exploration is `not_selected` with empty detail, and a weaker later Formula 1 story is `not_selected`; an analysis story below the cut is `not_selected` (not `analysis_cap`); one that outranked the pick is `analysis_cap` while a weak one is not

Failures: none

Beyond the brief:
- Low: a story first passed over for the topic floor and later blocked by a cap while it outranked a pick is logged as the cap, because `capped` is checked first. Under the spec's "recorded when the loop skips it", the first skip was the topic floor. This affects the label only.
- Low: a story that fails grounding on one attempt and is then dropped by validation on the retry is logged as `dropped_grounding`. This affects the label only.
Notes:
- The implementer's test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap cannot fail: only 2 Formula 1 stories are picked against a cap of 3, so it survived a mutant that labels displaced and capped stories from end counters. I left it in place; my added test closes the gap.
- Mutation checks ran on copies of src/ in the scratchpad (repo code untouched), with PYTHONPATH pointing at them.
- A guard refused `rm -rf` on not-yet-existing scratchpad mutant directories. I did not retry the removal; I used new directories instead. The scratchpad mutant copies are left for cleanup.
