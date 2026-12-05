# EAR-59b implementation report

Status: DONE
Summary: An unexpected error in a first-episode job's run now rolls back, then accounts for the run's whole spend
(stage in flight included) through the helper the timeout uses, now generalised with an `outcome` argument.
The job is still `failed` / `error` and the runner returns 1, even if the accounting raises.

Files changed:
- src/earbrief/jobs.py (changed): `_account_for_timeout` renamed `_account_for_failed_run(..., outcome)`; the `except Exception` branch calls it with `outcome="error"` inside its own try/except.
- tests/test_jobs.py (changed): `failing_clock`, `test_an_unexpected_error_counts_the_runs_whole_usage_once` (script and tts stages, earlier spend 7/3, independent reference run, marker and feed token absent from stdout, stderr and log), `test_an_unexpected_error_still_fails_the_job_when_the_accounting_fails`.
- docs/specs/first-episode-jobs.md: step 11 was already in the working tree and matches the code. I did not edit it. No README change (README does not describe job outcomes; not checked beyond the brief's note).

Done when:
- Error after committed stages, spend and `pipeline_runs` row, job state, return 1: the new parametrized test (script, tts).
- Accounting failure still settles the job and returns 1: the second new test.
- EI-8, no message, token or email in log or stderr: assertions in the first new test.
- Existing tests unchanged: `scripts/test.sh tests/test_jobs.py` gave 55 passed, last line `== all checks passed`.
- Full `scripts/test.sh` with no arguments: exit code 0, final line `== all checks passed`.

Tests: full scripts/test.sh (no arguments), exit 0, 0 failed, 0 skipped in its last visible summary (JS block: `fail 0`, `skipped 0`). The pytest pass count was not captured because the run's output was piped through `tail -6`. Last line: `== all checks passed`. Earlier targeted run: scripts/test.sh tests/test_jobs.py, 55 passed, 0 skipped, 0 failed.
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none
