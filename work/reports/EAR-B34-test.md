# EAR-B34 test report

Status: PASS
Suite: scripts/test.sh --shard 1/5..5/5, each ending `== all checks passed` (2/5: 548 passed, 27 deselected; 3/5: 590; 4/5: 628; 5/5: 543; 1/5 pytest count not captured, lint/format/migrations/Worker 15/15 passed), 0 skipped, 0 failed

Done when:
- Lock-wait race, both return the user, active, sub set once: proven by test_two_first_sign_ins_for_one_invited_user_both_sign_in_as_them (test_api.py, where the apple_signin tests live). Deterministic: the first connection holds the FOR UPDATE lock uncommitted, and the second commits only after pg_stat_activity shows its backend waiting on a Lock. The 10 ms poll waits for that state and is not itself the race. Against the old code the woken FOR UPDATE row has apple_sub == sub, so it reaches `SELECT 1 ... apple_sub = :sub`, which now sees the committed row and raises NotInvited, so the test fails. Its `listeners_made == 1` check is always true (count of one user row); my probe below adds a real one-listener check.
- Unique-violation path: proven by test_a_sub_taken_between_the_checks_and_the_write_signs_in_as_its_holder and ..._whose_holder_cannot_sign_in_is_not_invited. B blocks on the unique index (confirmed the same way), then X commits. Old code: IntegrityError escapes and aborts the transaction, so both tests fail. The tests also check that the transaction is still usable afterwards.
- Single request, AppleConflict, lapsed-invite holder NotInvited unchanged: existing tests in test_api.py and test_api_probes.py pass, and the diff does not change them.
- Key fetch logs one WARNING with the cause and still raises: proven by test_a_failed_key_fetch_logs_one_warning_with_the_cause (OSError, missing keys, HTTP 503; no token or nonce in caplog), plus my probes on the real default_fetch.
- Timeout branch settles failed/timeout when accounting raises: proven by test_a_timeout_still_fails_the_job_at_once_when_the_accounting_fails (mirrors the EAR-59b error test; returns 0; warning logged). Old code: the OSError escapes run_next, so the test fails.
- Shards 1/5..5/5 green: yes, see above.

Tests added:
- tests/test_b34_probes.py: `_APPLE_SUB_UNIQUE` is the real unique constraint on users.apple_sub. A unique violation on another index (temporary `lower(apple_sub)` index) and a CHECK violation are re-raised as IntegrityError, not taken for a race, and the savepoint leaves the outer transaction usable. Two first sign-ins at once create exactly one listener. Real default_fetch through a stubbed httpx.get (no network): a non-JSON body logs JSONDecodeError and a 503 logs "HTTPStatusError (HTTP 503)", one warning each, with no token or nonce. A malformed key in the document logs no key material.

Failures: none

Beyond the brief: none. EI-8: the new log lines carry only an exception type name, an HTTP status or a job id. No exception message, token, nonce, key or email.
Notes: The race tests commit to the loop database and clean up through the `committed_users` fixture. If a run is killed partway through, rows for race-a/race-b@example.test can be left behind, and the fixture deletes them on the next run. Each shard takes 4-6 minutes.
