# EAR-60b implementation report

Status: DONE
Summary: Account deletion per docs/specs/account-deletion.md: migration 0027, `account.delete_account` with refusals, retired spend counted in the global cap, an audio deletion queue drained by `jobs run-next` and the morning run (independent of AUDIO_CLEANUP), and the `/account/delete` pages.

Files changed:
- migrations/versions/0027_account_deletion.py (new): `retired_spend`, `audio_deletions`; downgrade drops both
- src/earbrief/account.py (changed): `CannotDelete`, `delete_account` (savepoint, build lock released on every path)
- src/earbrief/guards.py (changed): global spend adds that date's `retired_spend`
- src/earbrief/audio_deletions.py (new): `drain`, best effort, touches only `episodes/<id>.mp3` and `segments/<id>/`
- src/earbrief/jobs.py, src/earbrief/run.py (changed): drain at the start of each tick, and as its own step after the morning run
- src/earbrief/web/app.py (changed): GET/POST `/account/delete`, `can_delete` on `/account`
- src/earbrief/web/templates/account_delete.html, account_deleted.html (new); account_episode.html (changed): delete link, hidden for the admin
- scripts/render-pages.py (changed): renders the new page (seeds a non-primary listener)
- tests/test_account_deletion.py (new, 24 tests); tests/test_web_layout.py, tests/test_web_layout_probes.py (changed): new page name only
- README.md (changed): account deletion and audio queue sections

Done when:
- Completeness, spend, refusals, pages, audio, migration 0027, EI-8: met by tests in tests/test_account_deletion.py
- Structure test: `account_delete` added to tests/test_web_layout.py
- README updated, and the full suite passes (below)

Tests: scripts/test.sh, 1845 passed, 0 skipped, 0 failed (27 deselected). The count is from the first full run (1843 passed, 2 failed); the rerun after the fix printed only the last line.
Last line of the final run: `== all checks passed`
Migrations: 0027: adds `retired_spend` and `audio_deletions`; downgrade tested with rows
Paid calls: none
Tests whose expected result changed: tests/test_web_layout_probes.py: the expected-pages map gained "account_delete": 200 (a new page; no existing expectation changed)
Deviations from the brief: none
Questions for the orchestrator: none. compose mounts checked: jobs and worker are read-write, web read-only; nothing changed.

## Fix round 1

Status: DONE
- src/earbrief/account.py: `delete_account` takes `pg_try_advisory_xact_lock(jobs.EPISODE_BUILD_LOCK)`; the try/finally unlock and the savepoint are gone, so the lock ends with the caller's transaction. `_delete_rows` raises `CannotDelete("admin")` after the `FOR UPDATE` when `listener_id` is NULL or primary. The docstring says the connection must be in a transaction, not AUTOCOMMIT.
- src/earbrief/run.py: `audio_deletions` imported at the top (jobs.py already did); the lazy import is dropped.
- tests/test_account_deletion.py: `test_the_lock_is_released_after_a_success_and_after_a_failure` is replaced by `test_the_lock_is_held_until_the_transaction_ends_and_free_after_a_rollback` (held after a failure and after the delete, free after the rollback), plus `test_the_lock_is_free_after_the_deleting_transaction_commits` (real commit) and `test_deleting_an_already_deleted_user_is_refused_and_changes_nothing`. No other test changed.
- Note: the rollback test makes the conn fixture's teardown print an SAWarning ("transaction already deassociated"); it does not fail.
Tests: scripts/test.sh, 1854 passed, 0 skipped, 0 failed (27 deselected)
Last line of the final run: `== all checks passed`
Deviations: none. Paid calls: none.
