# EAR-B38 implementation report

Status: DONE
Summary: an unexpected exception in one listener's run, in the morning run or a tick, is now contained: the database is checked, spend and an `error` run row are recorded best effort, only the type is logged, and the run goes on.

Files changed:
- src/earbrief/run.py (changed): crash containment in `run_one`, `_require_database`, `_record_crash_spend`, no exception escapes a concurrent task
- src/earbrief/worker/pipeline.py (changed): caller-supplied partial `PipelineResult`; `cluster` counts only after its checkpoint
- src/earbrief/guards.py (changed): `spend_so_far`, `set_spend` (shared daily_spend write); src/earbrief/jobs.py (changed): uses them
- tests/test_run_crash.py, tests/test_run_crash_more.py, tests/run_crash_support.py (new): 24 tests and helpers
- README.md (changed): crash behaviour under "With more than one listener" and the tick paragraph

Done when (tests in test_run_crash.py, or `more:` test_run_crash_more.py):
- 2 of 4 crashes, concurrency 1 and 2: test_one_listeners_crash_costs_only_them_and_logs_only_its_type (also proves type-only log and output)
- row and daily_spend hold real usage once: test_a_crash_counts_everything_the_run_used_once_on_top_of_earlier_spend
- primary crashes before stories, and in a tick: more: test_the_next_listener_builds_..., test_a_tick_survives_the_primarys_crash
- after/before cluster commit, and rerun (EI-6): more: test_stories_are_not_rebuilt_..., test_a_crash_in_cluster_before_its_commit_...
- OperationalError, terminated backend, unreachable database: test_an_operational_error_..., test_an_unreachable_database_ends_the_run
- failed spend/row write: test_a_failure_recording_a_crash_stops_nobody (and test_a_failure_reading_earlier_spend_...)
- existing tests unedited: all pass; README: updated

Tests: scripts/test.sh, split into foreground calls, final code; every call below ended `== all checks passed`:
- test_run_crash.py (-k groups, 5 + 9) and test_run_crash_more.py (-k groups, 4 + 4 + 2): 24 passed
- test_run.py test_guards.py test_shards.py: 83 passed; test_run_concurrency_more.py test_metrics.py: 52 passed
- test_run_concurrency.py (-k groups covering all 21 functions, 22 + 5 + 3 + 4 with overlap): passed
- test_delivery_tick.py: 56 passed; both probe files: 27 passed; test_jobs.py: 36 passed; test_jobs_more.py: 24 passed
- The full suite was not run (CI stands in, rule 14).

Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none. Note: `write_run_best_effort` now logs the exception type only, for every caller (EI-8). In a tick `morning_runs.stories_built_at` is still set only by the primary's run, as after a `PipelineError`.
Environment: the machine kept sleeping (on battery), so several calls overran 10 minutes; I stopped those (my own tasks) and reran smaller groups, with `caffeinate -i`. Killed runs leave committed rows in the loop database (two test_guards cases then saw 4 listeners); `FRESH_DB=1` cleared it. One block also started two runs side by side by mistake; both were stopped and their tests rerun.
Questions for the orchestrator: none
