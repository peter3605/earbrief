# EAR-65 test report

Status: PASS
Suite: scripts/test.sh, 1291 passed, 0 skipped, 0 failed (27 deselected by the script, plus 15/15 email Worker tests); final line "== all checks passed"

Done when:
- Two listeners (52 and 3), only listener 1's two oldest selected, every feed episode kept: proven by test_only_the_episodes_beyond_a_listeners_latest_fifty_are_selected
- Unpublished, no-row, non-numeric, cache/ never selected: proven by test_unpublished_unknown_oddly_named_and_cached_files_are_never_selected (also a `.partial` temp file and no-row segment dirs); added test_symlinks_and_a_segment_path_that_is_a_file_are_never_selected
- Segment dirs before D-7 selected whatever status, D-7 kept: proven by test_segment_directories_older_than_seven_days_go_whatever_their_status (boundary day and D-8 both present); added test_segment_directories_of_every_listener_are_selected
- Selected removed, nothing else changes, second run removes nothing (EI-6): proven by test_removal_takes_the_selected_files_only_and_a_second_run_takes_nothing; added test_the_morning_run_deletes_nothing_unset_and_cleans_once_when_set (same date through `run._main` twice)
- AUDIO_CLEANUP unset deletes nothing, set deletes: proven by test_with_the_setting_unset_nothing_is_deleted_and_set_it_is (helper level) and the added _main-level test above; value parsing by test_other_values_leave_it_off / test_one_and_true_turn_it_on
- Raising cleanup keeps exit code and episode status, one log line: proven by test_a_cleanup_that_raises_changes_neither_the_exit_code_nor_an_episode (exit 0, empty episodes table) and the added test_a_raising_cleanup_keeps_a_failed_runs_exit_code_and_every_episode (55 rows, a listener failing: exit 1 with or without cleanup, rows and files unchanged, one line)
- `/feed.xml` per listener unchanged after cleanup: proven by test_every_feed_lists_the_same_episodes_after_cleanup (both listeners' tokens)
- README updated, scripts/test.sh passes: README has the Cleanup bullet, settings row and checklist link; box compose worker sets `AUDIO_CLEANUP: "1"` with `<<: *settings` kept, so no setting is lost; suite passes

Tests added:
- tests/test_audio_cleanup.py: `run._main` wiring on a rolled-back connection (unset/set/rerun same date, primary and guest files kept, rows unchanged); a raising `remove` during a run where one listener fails; segment dirs of a second listener; symlinked episode file and segment path that is a file or a symlink never selected or followed

Failures: none

Beyond the brief:
- Low: a `published` episode with `audio_url IS NULL` is outside `_PUBLISHED`, so its file is selected even if it is the latest; `/audio/<id>.mp3` (`_IS_PUBLISHED`) would still have served it. Matches the spec's "exactly as the feed chooses"; publish normally always sets `audio_url`.
- Low: `remove` uses `shutil.rmtree(..., ignore_errors=True)` and counts the directory as removed even if deletion failed, so the summary line can overstate.
Notes: the implementer's raise test runs `_main` against the real engine with an empty episodes view, so its "no status changed" check was vacuous; the added test covers it with rows.

## Round 2

Status: PASS
Suite: scripts/test.sh, 1295 passed, 0 skipped, 0 failed (27 deselected; email Worker 15/15); final line "== all checks passed"

Fix round 1 changes:
- Rendered segments kept (spec corrected): proven by test_segment_directories_older_than_seven_days_go_whatever_their_status (old `rendered` dir asserted kept, old `scripted` and `published` selected); added test_the_morning_run_keeps_an_old_rendered_episodes_segments through `run._main`
- Own transaction with lock/statement timeouts: added test_a_locked_episodes_table_makes_the_cleanup_give_up_not_wait (another connection holds ACCESS EXCLUSIVE on `episodes`; cleanup gives up in about 5s with one "lock timeout" line)
- Import inside the guarded call: proven by test_an_import_error_in_the_cleanup_is_logged_and_not_raised (would fail if the import were at module level or uncaught, or if the step returned early)
- `remove` per-path OSError, honest counts, `failed` in summary: proven by test_a_path_that_cannot_be_removed_is_counted_and_the_rest_still_go and test_the_summary_is_one_line
- Round 1 done-when items: all still proven by the tests listed above

Implementer's edits to my tests: (1) test_the_morning_run_deletes_nothing_unset_and_cleans_once_when_set: old episode `rendered` -> `scripted`, which the corrected spec requires, and the set of removed paths is still asserted exactly; (2) `_TestEngine` / `ConnEngine` gained `begin = connect` because the step now calls `engine.begin()`. Neither change weakens a test.

Tests added: tests/test_audio_cleanup.py: lock-timeout give-up on the real engine (rolled back, nothing committed); a rendered episode's old segments kept through a full `_main` run
Failures: none
Beyond the brief: nit: in src/earbrief/run.py the new AUDIO_CLEANUP_* constants sit between the sessionize comment and SESSIONIZE_* constants, so that comment now reads as if it describes them. Still open from round 1, low: a `published` episode with NULL `audio_url` gets its file selected (per spec)
Notes: the lock test takes about 5s
