# EAR-69c review report

Verdict: PASS
Summary: Test-only change. `clear_other_listeners` is now bounded as the brief's "## Changes" asks:
direct non-cascading FKs to `listeners`, plus the users' own non-cascading children, and nothing further.
`committed` uses it, the probe tests would fail against HEAD's function (the tester confirmed this), the
Covers docstrings are updated and `_blocked_signin` cleans up on timeout. Small, clear, no app code.

Findings:
- [Note] tests/conftest.py:86-95: listener 1 and its user are safe. The child delete only matches
  `user_id IN (SELECT id FROM users WHERE listener_id <> 1)`, so it leaves out listener 1's user and,
  because `NULL <> 1` is not true, also leaves out waitlisted or invited users with no listener. The
  `users` delete uses the same predicate. It never reaches items or stories. A leftover it does not
  cover raises a ForeignKeyViolation instead of walking on. Tests cover this:
  `test_conn_cleanup_keeps_listener_1s_user_its_rows_and_unattached_users` and `..._through_a_shared_story`.
- [Note] tests/conftest.py:107: `_fk_columns` now leaves out SET NULL foreign keys as well as CASCADE ones.
  HEAD's function only left out CASCADE. No migration declares a SET NULL foreign key to `listeners`
  (they reference `episodes` and `segments` only), so nothing changes today. A future SET NULL table
  would keep its rows with a NULL `listener_id`. That is consistent with the docstring.
- [Note] tests/test_run_concurrency.py:195: `wipe()` calls `clear_other_listeners(conn)` after the
  TRUNCATE, inside `engine.begin()`. The other `DELETE FROM listeners` sites target specific ids
  (`committed_users` in test_api.py, and the probe files), not `id <> 1`, so it was right to leave them.
- [Note] tests/test_api.py:919-927: if the wait times out, the code terminates the backend, closes `other`
  and re-raises the AssertionError. The caller's `second` is never assigned, so `_blocked_signin` has to
  close `other` itself, and it does. `other.close()` can race the worker thread, which is still using
  `other` until the terminate error reaches it. At worst that swaps the AssertionError for a different
  error. The shard still fails and does not hang, which is the brief's goal. Optional hardening:
  `concurrent.futures.wait([future], timeout=5)` before `other.close()`.
- [Note] tests/test_schema.py:394: the section comment says "the recursive cleanup", but the cleanup is
  now bounded. Change it to "bounded cleanup" the next time this file is touched.
- [Note] No existing assertion was narrowed. The changes to test_api.py and test_apple.py are a docstring
  and the try/except only. test_schema.py only adds lines, and
  `test_conn_cleanup_removes_listeners_that_have_referencing_rows` is unchanged. The only expectation that
  changed is in `test_conn_cleanup_ends_on_a_reference_cycle`, which was written in this task and changed
  as "## Changes" directs. It keeps the self-reference and termination checks.

Invariants checked: EI-3 (scripts/test.sh and its environment are unchanged, and there are no provider
calls), EI-4 and EI-10 (not touched: no app code, no migration). All hold.
For the orchestrator: none.
