# EAR-65 implementation report

Status: DONE
Summary: `src/earbrief/audio_cleanup.py` selects (`select`, deletes nothing) and removes (`remove`) old
episode files (published, outside each listener's latest 50, using the feed's own `_PUBLISHED` query
and `FEED_LIMIT`) and segment directories (episode_date before D - 7 days). `run._main` calls it
best effort after the listener loop, only when `AUDIO_CLEANUP` is `1`/`true`; the box compose worker
sets it.

Files changed:
- src/earbrief/audio_cleanup.py (new): selection, removal, summary log, `enabled()`
- src/earbrief/run.py (changed): `audio_cleanup_best_effort`, called after the listener loop
- box/docker-compose.box.yml (changed): worker `AUDIO_CLEANUP: "1"`
- tests/test_audio_cleanup.py (new): the done-when tests
- README.md (changed): Stage 6 cleanup bullet, settings table row, link to the apps-infra checklist

Done when:
- Two-listener selection (52 and 3): test_only_the_episodes_beyond_a_listeners_latest_fifty_are_selected
- Unpublished, no-row, odd names, cache/ never selected: test_unpublished_unknown_oddly_named_and_cached_files_are_never_selected
- Segment boundary D-7: test_segment_directories_older_than_seven_days_go_whatever_their_status
- Removal exact, second run removes nothing: test_removal_takes_the_selected_files_only_and_a_second_run_takes_nothing
- Setting unset/set: test_with_the_setting_unset_nothing_is_deleted_and_set_it_is (+ value parametrized tests)
- Raising cleanup, exit code/episodes unchanged, one log line: test_a_cleanup_that_raises_changes_neither_the_exit_code_nor_an_episode
- Feeds unchanged: test_every_feed_lists_the_same_episodes_after_cleanup (both listeners)
- README, scripts/test.sh: done, passes

Tests: scripts/test.sh, 1287 passed, 0 skipped, 0 failed (27 deselected by the script); final line "== all checks passed"
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none

## Fix round 1

- Segment directories of `rendered` episodes are kept (query `status <> 'rendered'`; docstring and
  README say why). Test `test_segment_directories_older_than_seven_days_go_whatever_their_status`
  now makes the old unpublished episode `scripted` and adds an old `rendered` one asserted kept.
- `audio_cleanup_best_effort` uses `engine.begin()` with `SET LOCAL lock_timeout` /
  `statement_timeout` (`AUDIO_CLEANUP_LOCK_TIMEOUT` 5s, `AUDIO_CLEANUP_STATEMENT_TIMEOUT` 60s in run.py).
- `earbrief.audio_cleanup` is imported inside the guarded call; test
  `test_an_import_error_in_the_cleanup_is_logged_and_not_raised`.
- `remove` catches `OSError` per path, counts only real removals and bytes, continues, and `Removed`
  and the summary line carry a `failed` count; test
  `test_a_path_that_cannot_be_removed_is_counted_and_the_rest_still_go`.
- Tests whose expected result changed: the tester's `test_the_morning_run_deletes_nothing_unset_and_cleans_once_when_set`
  used an old `rendered` episode expected to be removed; now `scripted` (spec keeps rendered). The
  two fake engines in the file gained `begin = connect` because the step now calls `engine.begin()`.
- Tests: scripts/test.sh, 1293 passed, 0 failed, final line "== all checks passed".
