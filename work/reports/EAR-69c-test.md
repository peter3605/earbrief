# EAR-69c test report

Status: PASS (round 2, after fix round 1; round 1 was FAIL)
Suite: scripts/test.sh --shard 1/9 ... 9/9 on the current tree, each ending `== all checks passed`. Shards 2-9: 2270 passed, 0 skipped, 0 failed (shard 1's pytest count not captured). Last line of 9/9: `== all checks passed`.
Wall s / 1-min load at start: 1: 157/2.1, 2: 177/3.4, 3: 181/6.7, 4: 109/4.7, 5: 159/3.8, 6: 158/2.5, 7: 164/4.1, 8: 165/3.3, 9: 163/3.7. All well under 600 s.

Done when:
- `committed` uses the shared cleanup: met, read in test_run_concurrency.py wipe(); shard 2 passes. The other `DELETE FROM listeners` sites (test_api.py, test_api_onboarding_probes.py, test_waitlist_probes.py) target specific ids, not the bare `<> 1`.
- Leftover listener whose user has a session and a sign-in link: proven by test_conn_cleanup_removes_a_leftover_listener_whose_user_has_a_session_and_link. I ran it again against HEAD's conftest from a scratch copy of tests/ (no repo file touched). It and my keeps-listener-1 test raise ForeignKeyViolation on signin_links_user_id_fkey (2 failed, 3 passed).
- Covers docstrings: met, read in test_api.py and test_apple.py.
- `_blocked_signin` timeout: met, read. On timeout it runs pg_terminate_backend, closes `other` and re-raises.
- Narrowed and full runs end `== all checks passed`: met. The four named files are in shards 2, 4, 5 and 6.
- Listener 1, its users and their rows are kept: proven by test_conn_cleanup_keeps_listener_1s_user_its_rows_and_unattached_users and test_conn_cleanup_never_deletes_listener_1s_rows_through_a_shared_story, both pass. The shared-story case now refuses (items.raw_item_id is NO ACTION) and deletes nothing, which the test accepts.

Bounded function: I read the code and checked the catalog. It deletes only (1) from tables with a direct non-cascading, non-SET-NULL FK to `listeners` (column <> 1), and (2) before `users`, from sessions and signin_links for the users of leftover listeners. Then it deletes the listeners. It never deletes from items or stories and walks no further. It still runs `DELETE FROM raw_items WHERE listener_id <> 1`, because raw_items has a direct listener FK, as HEAD's function did. Any items row on such a raw_item makes it raise rather than walk on.

Tests added (tests/test_schema.py, round 1):
- test_conn_cleanup_keeps_listener_1s_user_its_rows_and_unattached_users: listener 1's user and a waitlisted user keep their sessions and links. The leftover user's are removed.
- test_conn_cleanup_never_deletes_listener_1s_rows_through_a_shared_story: listener 1's candidate_outcomes and story_items survive (or the cleanup refuses).
- test_conn_cleanup_ends_on_a_reference_cycle: changed in fix round 1 only as the brief's Changes describe. It expects IntegrityError on probe_cycle_b_a_id_fkey in a savepoint (b keeps 2 rows), deletes the blocking b row, then checks a=[2], b=[20], self=[2]. The other two tests read as I wrote them. I kept no copy of round 1's file, so this is by reading, not a byte diff.

Failures: none.
Round 1's failure: the recursive cleanup deleted listener 1's candidate_outcomes through a shared story. It is fixed: the walk is gone.
Beyond the brief: round 1's two Low notes no longer apply. There is no walk, and SET NULL FKs are now skipped.
Notes: none.
