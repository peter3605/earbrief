# EAR-B38 test report

Status: PASS
Suite: scripts/test.sh in 7 narrowed foreground calls (rule 14), 287 passed, 0 skipped, 0 failed. Full suite not run; CI stands in.
Each call's last line was `== all checks passed`: test_run_crash (14); test_run_crash_more + test_shards (46, with
my 2 new tests); test_run + test_guards + test_run_concurrency_more (53); test_run_concurrency (31);
test_delivery_tick (56); both tick probe files (27); test_jobs + test_jobs_more (60).

Done when (tests in test_run_crash.py; `more:` is test_run_crash_more.py):
- Listener 2 of 4, concurrency 1 and 2: proven by test_one_listeners_crash_costs_only_them_and_logs_only_its_type (events force the overlap at 2)
- Row and daily_spend hold real use, once: proven by test_a_crash_counts_everything_the_run_used_once_on_top_of_earlier_spend (primary), more: test_a_concurrent_crash_records_that_listeners_spend_only (added)
- Primary crashes before the stories, run and tick: proven by more: test_the_next_listener_builds_the_stories_when_the_primary_crashes_before_them, test_a_tick_survives_the_primarys_crash
- Crash after cluster committed: proven by more: test_stories_are_not_rebuilt_after_a_crash_past_cluster_and_a_rerun_resumes
- Crash in cluster before its commit: proven by more: test_a_crash_in_cluster_before_its_commit_does_not_count_as_built and test_a_failed_commit_of_cluster_does_not_count_as_built (added)
- Rerun after a crash (EI-6): proven by the same "not rebuilt ... rerun resumes" test (rows and audio hashes unchanged, resumes at `rendered` with 0 spend)
- Type only in log and output: proven by the first test (marker string, DEBUG level, stdout and stderr)
- OperationalError, terminated backend, unreachable database, both phases: proven by test_an_operational_error_with_the_database_answering_costs_one_listener, test_an_unreachable_database_ends_the_run
- Failed spend or row write: proven by test_a_failure_recording_a_crash_stops_nobody (sequential phase; the code is the same in both)
- Existing tests unedited: confirmed with git status; the brief's files all pass
- README updated: read; both places match the code
- Brief's test list passes: yes, split as above

Tests added:
- tests/test_run_crash_more.py: a commit that fails after `cluster` returned. The implementer's cluster tests raise inside
  `cluster`, so they would also have passed with the old append-before-commit order.
- tests/test_run_crash_more.py: a crash in the concurrent phase with a rolled-back paid stage and earlier spend; each listener's
  row and spend are exactly their own.

Failures: none

Beyond the brief:
- Low (from reading, not tested): in `run_concurrently`, an `OperationalError` from `engine.connect()` itself, before `run_one`, gets
  no second try. One refused connection ends the run as `stage=database`, though the other listeners still finish.
- Low (from reading, not tested): an exception after `_run_listener` wrote its `published` row (for example stdout closed) would add a
  second row, `error`, for a published episode.
Notes: I did not mutate src/ to check that tests fail; that judgement is from reading. On battery, no call passed 5 minutes with
`caffeinate -i`. FRESH_DB was not needed.
