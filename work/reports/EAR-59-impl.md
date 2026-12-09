# EAR-59 implementation report

Status: DONE
Summary: Onboarding "about" save queues one first-episode job per listener (when FIRST_EPISODE_JOBS is on). A separate `jobs run-next` runner builds it for that listener only, under a session advisory lock shared with the morning run. The subscribe page shows job state and polls a progress route.

Files changed:
- migrations/versions/0026_jobs.py (new): `jobs` (unique listener_id+kind) and `morning_runs` tables, additive
- src/earbrief/jobs.py (new): locks, queueing, state messages, marker, runner (stale sweep, quiet window, cap, preflight, deadline)
- src/earbrief/run.py (changed): takes the lock, writes the marker, releases in finally; `_run_morning` split out; checkpoint param
- src/earbrief/guards.py (changed): check_published skips a late joiner
- src/earbrief/onboarding.py (changed): `complete` locks the row, so a double submit queues once
- src/earbrief/web/app.py (changed): enqueue on save, `GET /onboarding/first-episode`, `first_episode_jobs` config
- src/earbrief/web/templates/onboarding_subscribe.html, onboarding_about.html (changed): status notice, polling, submit disable
- box/docker-compose.box.yml (changed): `jobs` service (profile `jobs`, does not set FIRST_EPISODE_JOBS)
- README.md, docs/shared-box.md (changed): lock/marker, jobs, setting, runbook
- tests/test_jobs.py (new); tests/conftest.py, tests/test_run_concurrency.py (changed): truncate/WIPED list gains jobs, morning_runs

Done when:
- Job queued once per listener, setting off queues nothing (EI-11): test_jobs queueing tests, double submit, from_env
- Builds only its own listener (EI-4), one episode per date (EI-6): runner end-to-end, already-published tests
- Date rule, quiet window, lock, cap, timeout, stale, failed not retried: matching test_jobs tests
- Progress route per state, no-store, 404s, no cross-user view: progress route tests
- Morning marker and lock, late joiner: marker/lock tests, check_published test
- Migration up/down: migration test in test_jobs.py
- Outcome holds a stage name only, no secrets logged (EI-8): "no secrets printed" test

Tests: scripts/test.sh, 1732 passed, 27 skipped (deselected), 0 failed
Last line of final run: `== all checks passed`
Migrations: 0026_jobs: adds jobs and morning_runs; downgrade drops both, tested
Paid calls: none
Tests whose expected result changed: none (conftest TRUNCATE and WIPED lists only extended)
Deviations from the brief: none. Notes: `script.window(episode_date)` is the 48h ending at the end of that UTC date, so a job dated yesterday finds yesterday's stories. A timeout or skipped job writes no pipeline_runs row. Nothing shows in `started_only` when state is none.
Questions for the orchestrator: none

## Fix round 1

Status: DONE
1. jobs.py: the job runs with `labelled=True`; the failed-stage test now asserts the alert body names `(late)`.
2. box/docker-compose.box.yml: comment names `earbrief-first-episodes.timer`; header lists the timer and the `jobs` service.
3. Timeout spend: `_run_listener` (run.py) takes optional `tokens`/`chars` budgets (default unchanged); the job passes its own. After the rollback, `_account_for_timeout` sets that listener/date `daily_spend` to the pre-job row plus the run's whole usage (absolute, so nothing is counted twice whatever earlier checkpoints committed), and writes a `pipeline_runs` row with outcome `timeout`, tokens, characters and cost. `run_pipeline` is unchanged. The timeout test checks the spend (7+used, 3+used) and the run row.
Test expectation changed: test_the_runner_prints_no_secret asserted `"late" not in output`; with `labelled=True` the run line is now prefixed `[late]`, as in a multi-listener morning run. It now asserts no `@` and no `/feed.xml` (the token assertion is kept).
The tester's 7 tests still pass. I ran a subset with pytest directly once before the full run; all other checks went through scripts/test.sh.
Tests: scripts/test.sh, 1739 passed, 0 skipped (27 deselected), 0 failed. Last line: `== all checks passed`
Paid calls: none. Migrations: none.
