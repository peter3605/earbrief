# EAR-59 test report

Status: PASS (fix round 1 re-verified)
Suite: scripts/test.sh, 1743 passed, 0 skipped (27 deselected, as in CI), 0 failed. Last line: `== all checks passed`

Done when (round 0, still holding):
- Queueing, a job builds the episode, the date, the quiet window and lock, outcomes, the morning run, the 06:00 check, progress, migration 0026, docs: proven by the tests named in round 0 in tests/test_jobs.py (all still pass), plus the 7 tester tests from round 0.

Fix round 1:
- 1. Failure alert names the listener (`labelled=True`): proven by test_a_failed_stage_fails_the_job_with_the_stage_and_it_is_never_retried (asserts `(late)` in the ntfy body).
- 2. Compose comments: read box/docker-compose.box.yml. The header lists `earbrief-first-episodes` and the `jobs` service, and the `jobs` comment names `earbrief-first-episodes.timer`. OK.
- 3. Timeout spend: proven by test_a_checkpoint_past_the_deadline_fails_the_job_with_timeout_and_publishes_nothing (the implementer's) and test_a_timeout_after_committed_stages_counts_the_runs_whole_usage_once[script|tts|publish] (added).
  - My test times out at each checkpoint after earlier stages have committed their spend, with an earlier `daily_spend` of (7, 3).
  - It checks the result against an independent figure, the `daily_spend` of an identical listener whose job ran to the end with the TTS cache cleared.
  - In every case `daily_spend` = earlier + the run's whole usage, and there is exactly one `pipeline_runs` row with `outcome = 'timeout'` and the same usage. At the script checkpoint, TTS never ran, so the run used no characters.
  - The test fails if the stage in flight loses its spend (the tts case would show 3 characters, not 3 + 3185) or if spend is counted twice (tokens would double).
- The changed test_the_runner_prints_no_secret:
  - It still asserts the feed token is absent from stdout, stderr and the log, so feed tokens are covered fully.
  - Allowing the name is right: account listeners are named `listener-<id>` (accounts.activate), not by email.
  - Gap: its `@` and `/feed.xml` checks cover stdout and stderr only, not the log, and its listener is not a real account. I added test_a_real_accounts_job_names_it_only_by_its_listener_label_everywhere. It onboards a real invited account with an email and feed token, fails the job at the script stage, and asserts that stdout, stderr, the log and the ntfy request carry `listener-<id>` and no token, email, `@` or `/feed.xml`.
  - With that added, EI-8 is fully checked for the job path.

Tests added (this round, tests/test_jobs.py):
- test_a_timeout_after_committed_stages_counts_the_runs_whole_usage_once (3 cases): spend counted once and whole, and the timeout run row
- test_a_real_accounts_job_names_it_only_by_its_listener_label_everywhere: EI-8 on the failure and alert path for a real account

Failures: none

Beyond the brief:
- `_account_for_timeout` sets `daily_spend` to an absolute value (earlier + run). A write to the same listener and date by another process during the job would be overwritten. That is only possible if the morning run went ahead without the lock on the same date. Low.
- A timed-out job can leave the episode part-built for its date. This is noted in the brief and left as it is.

Notes: each full run takes about 20 minutes. macOS has no `timeout` command: one narrow run I wrapped in it printed nothing, and I re-ran it without it. My first draft of the EI-8 test also took the `conn` fixture, whose open TRUNCATE blocked committed writes. I removed it, and the test deletes its own `users` row.
