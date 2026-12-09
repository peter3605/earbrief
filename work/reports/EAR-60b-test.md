# EAR-60b test report

Status: PASS
Suite: scripts/test.sh, 1852 passed, 0 skipped, 0 failed (27 deselected). Email Worker 15 passed. Last line: `== all checks passed`
(First run, before my tests: 1845 passed, `== all checks passed`.)

Done when:
- Completeness: proven by test_every_row_keyed_by_the_listener_or_user_is_deleted. Tables come from information_schema and are compared against a fixed set by equality. It also checks that each table has at least one row before the delete. So a new listener- or user-keyed table fails the test until both the deletion and the test's setup handle it. raw_items is unchanged (EI-7), and the users row is checked (deleted, .invalid placeholder with 32 hex, listener_id NULL, no requested topics). The second listener's counts stay the same in every table.
- Spend: proven by test_the_days_global_spend_is_the_same_after_a_deletion (global_spent_cents unchanged, retired_spend = (1000, 500), pipeline_runs not added; a second deletion on the same date adds to the row).
- Refusals: proven by test_the_admin_and_the_primary_listener_cannot_be_deleted, test_a_held_build_lock_is_busy_and_nothing_is_deleted (the lock is held on a separate connection via jobs.try_acquire), test_the_lock_is_released_after_a_success_and_after_a_failure (checked from a second connection; the failure comes from patching _delete_rows), test_a_held_build_lock_is_409_..., test_the_admin_gets_404_and_no_link, test_the_primary_listeners_user_gets_404_too.
- Pages: proven by test_a_missing_or_wrong_confirmation_is_400..., test_success_clears_the_cookie_... (" Delete ", Max-Age=0, no-store, no email, token or id in the page; after deletion the old session, feed token, /listen, /audio and /feedback give 404), test_a_foreign_origin_is_403..., test_the_admin_gets_404_and_no_link.
- Audio: proven by test_drain_removes_only_the_queued_ids_files (only queued ids; the unqueued 1002 and cache/ stay), test_a_run_next_tick_removes_the_files_even_inside_the_morning_window (drains at 05:00 ET, before the quiet-window check), test_the_morning_run_drains_the_queue_with_audio_cleanup_unset, test_a_path_that_cannot_be_removed_stays_queued, test_a_tick_still_succeeds_when_a_path_cannot_be_removed, test_a_failing_drain_never_changes_the_morning_runs_exit_status.
- Migration 0027: proven by test_migration_0027_upgrades_and_downgrades_over_existing_rows.
- EI-8: proven by test_the_log_line_has_no_email_or_token (exact line; neither email, the token, feed.xml nor the placeholder is in any log record).
- EAR-57 structure: account_delete is in test_web_layout and the probes; the 400 and success responses also pass check_structure.
- README: the account deletion section, the queue, and S3 after the apps-infra change are present (read it).
- scripts/test.sh passes: see Suite.

Tests added:
- tests/test_account_deletion_probes.py (7 tests):
  - Delete form posted twice: the second post is 404, and the other listener is untouched.
  - A second call to the service is refused and does not double the retired spend.
  - The drain unlinks symlinks for episodes/<id>.mp3 and segments/<id> without following them; files outside AUDIO_DIR survive.
  - Queued ids with no files are counted as removed.
  - End to end on committed rows: delete through the service in its own transaction, then one run-next tick removes only that listener's files.
  - With a failing drain, the morning run still publishes the primary listener's episode (EI-11).
  - EI-4: a second listener's session deletes only its own listener.

Failures: none

Beyond the brief:
- Low: delete_account releases the session advisory lock inside the request, before the web transaction commits. A job that takes the lock in that window and builds for the same listener would block on the row lock and then fail with a foreign-key error. The window is milliseconds, and that listener's jobs row is being deleted, so a real occurrence is unlikely.
Notes: the full run takes about 16 minutes. The run-next and morning tests use committed rows (the committed fixture); my end-to-end probe deletes its leftover users row itself.

## Fix round 1

Status: PASS
Suite: scripts/test.sh, 1856 passed, 0 skipped, 0 failed (27 deselected); Worker 15 passed. Last line: `== all checks passed`
- Lock (items 1, 4): a mutation check put back the old session lock with the finally unlock. test_the_lock_is_held_until_the_transaction_ends_and_free_after_a_rollback then fails (`assert not lock_free`). test_the_lock_is_free_after_the_deleting_transaction_commits covers a real commit.
- Second delete (item 4): test_deleting_an_already_deleted_user_is_refused_and_changes_nothing fails when both listener checks are removed ("DID NOT RAISE"). The first check in delete_account already catches a deleted user, so this test does not prove item 2 on its own. I added direct tests on `_delete_rows`: test_the_deletes_refuse_a_user_whose_listener_went_while_it_waited and test_the_deletes_refuse_the_primary_listeners_user, in tests/test_account_deletion_probes.py. Both pass.
- Expected results: only the lock test was replaced, as the brief allows. Every other test in test_account_deletion.py has the same names and assertions as in round 1, and my 7 round-1 probes are unchanged and pass.
- SAWarning: it comes from conftest.py:98, where teardown calls `transaction.rollback()` after the test has already rolled back with `conn.rollback()`. The test runs nothing on conn after that rollback, so nothing is committed or left behind, and every later test passed. It hides nothing. Cosmetic.
- run.py: the lazy import is gone and audio_deletions is imported at the top; the failing-drain tests still pass.
- Docstring (item 3): says the connection must be in a transaction, not AUTOCOMMIT. Read and confirmed.
