# EAR-B32b test report

Status: PASS
Suite: scripts/test.sh, 2018 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`

Done when:
- Flag off (worker, --tick, check-published, --tick): proven by test_flag_off_* in test_delivery_tick.py, plus new probes that run the real code against rows and compare with today's behaviour (see below)
- Due times LA/London/Auckland/Kiritimati+Honolulu: proven by test_los_angeles_*, test_london_*, test_auckland_*, test_kiritimati_* (unit and end to end)
- Rerun changes nothing, failed resumes (EI-6): proven by test_a_rerun_changes_nothing_and_a_failed_episode_resumes
- Shared stages run/reused/rerun, clamp 30-1440: proven by test_shared_stages_run_for_the_primary_*, test_the_refresh_is_clamped_to_30_to_1440
- Window ends at now: proven by test_a_story_published_after_now_is_never_a_candidate, test_the_story_window_follows_each_ticks_now; with WINDOW_SLACK by new probes
- Non-primary tick never ends the quiet window; latest_built_date: proven by test_a_tick_without_the_primary_never_ends_the_primarys_quiet_window and new probes
- Tick check (14:30 not 13:30, late starter, one push): proven by test_an_la_listener_*, test_a_listener_who_started_after_0500_*, test_one_push_names_every_*
- Jobs local date before/after 05:00: proven by test_a_job_is_dated_yesterday_before_0500_local_* and the two flag-on job tests
- Primary survives another's failure or bad zone: proven by test_the_primary_publishes_when_* and new probes
- POST /account/time-zone without the field is 400, unchanged: proven by test_account_empty_or_missing_zone_is_400_and_changes_nothing
- Compose tick/check-tick, no flag: proven by test_the_box_compose_has_the_two_hourly_services_and_sets_no_flag
- README and docs/shared-box.md updated: checked by reading (one wrong number, see Beyond the brief)

Tests added:
- tests/test_delivery_tick_probes.py (20 tests):
  - Quiet window: Auckland and London ticks write no morning_runs. in_quiet_window is True from 04:45 to 06:59 ET, and also when checked from inside the primary's own tick (while his run_pipeline is running). It is False after his tick. July London at 04:00Z. A queued job stays queued at 05:05 ET after London's tick.
  - WINDOW_SLACK: an item fetched 5 min after the tick (no published_at) and one published 29 min after are used. Items published or fetched 31 min or 60 min after are not. A real tick computes every window (normalize, cluster, script) to end at now+30 min.
  - Flag off, real code paths: `worker` builds the primary, Auckland, LA and Kiritimati for the UTC date with window_end None. It writes morning_runs and no shared_stage_runs, and no tick code runs. `worker --tick` never creates an engine or runs preflight. `check-published` sends the same body and title as check_published does on the same rows, and names listeners in every zone. `check-published --tick` reads nothing and pushes nothing. `jobs run-next`: an Auckland job gets the latest built date (DAY, where flag on would give DAY+2), with window_end None. jobs.main passes DeliveryConfig(enabled=False).
  - Primary safety: when choosing another listener raises, that listener is skipped and logged by id, and the primary and the others publish. Bad zones `""`, `Etc/GMT+5`, `Mars/Base`, `america/new_york` and `UTC; --` on another row each count as ET. A bad zone on the primary's own row still builds him at 05:00 ET. A KeyError from another listener in the concurrent phase (LISTENER_CONCURRENCY=2) gives exit 1, and the primary and the rest still publish.

Failures: none

Beyond the brief:
- README.md line 1217 says a :45 zone (Asia/Kathmandu, +05:45) is built at "05:15 local". With hourly UTC ticks it is built at 05:45 local. Minor doc error; the behaviour is correct.
- WINDOW_SLACK lets a story published up to 30 min after the tick into the episode. The spec's "As built" accepts this; it is noted here only because spec step 5 says "after the tick".
Notes: the full suite takes about 26 minutes; the 20 new probes take about 3 of them. None were flaky.

## Round 2

Status: FAIL
Suite: scripts/test.sh, 2025 passed, 0 skipped, 1 failed (27 deselected). Stopped at the pytest step; last line: `1 failed, 2025 passed, 27 deselected, 3 warnings in 1800.96s (0:30:00)`

Checks from the fix round:
- A waiting tick builds nobody the first tick published or failed, and leaves `morning_runs` unchanged (started, finished and stories_built): proven by test_a_waiting_tick_builds_nobody_the_first_published_or_failed and test_a_waiting_tick_does_not_retry_a_primary_the_first_tick_failed. The first tick really runs, in a thread, inside the second tick's lock wait. Nothing is backdated.
- It still builds a listener the first tick **tried** whose build crashed: NOT MET, see Failures.
- A later real rerun resumes the failed listener once, and the primary's `morning_runs` stays as it was (EI-6): proven by test_a_later_real_rerun_still_resumes_the_failed_listener.
- A database error in the recheck still builds the primary: proven by test_a_database_error_in_the_recheck_still_builds_the_primary, for `due_listeners`, `shared_is_fresh` and the `pipeline_runs` query.
- Flag off is unchanged: `_main` has no changed lines. test_flag_off_worker_builds_every_zone_for_the_utc_date_with_todays_window fails if `delivery.due_listeners` (and so `_due_after_wait`) is ever reached, and it still passes.

Tests added:
- tests/test_delivery_tick_probes.py, section 5 (8 tests): the overlap above, the primary failing in the first tick, a crashed listener, a later rerun, and database errors in the recheck (3 cases).

Failures:
- test_a_waiting_tick_does_not_retry_a_listener_whose_build_crashed in tests/test_delivery_tick_probes.py: expected one attempt for the crashed listener, got two, and the second tick exited 1 instead of 0. Likely cause: `_due_after_wait` treats "tried" as "has a `pipeline_runs` row finished since `begun`". `_Morning.run_one`'s tick branch (run.py ~736-743) logs and skips a non-PipelineError failure but writes no `pipeline_runs` row, so the waiting tick sees that listener as untried and pays for a second build. Fix in non-test code: write a failed `pipeline_runs` row in that branch (stage "error"), or have the recheck know who was attempted some other way.

Beyond the brief:
- `write_run_best_effort` can drop a PipelineError's row (lock timeout). The waiting tick would then retry that listener too. Low risk.
- The recheck catches only `OperationalError`. Any other `SQLAlchemyError` there would stop the primary's tick. Low risk: these are plain SELECTs.
Notes: the full suite took 30 minutes. My first new tests used a run_in_background wrapper, so the wrapper's exit code was 0 even though pytest failed. The log is what counts.

## Round 3

Status: PASS
Suite: scripts/test.sh, 2026 passed, 0 skipped, 0 failed (27 deselected). pytest: `2026 passed, 27 deselected, 3 warnings in 1697.55s (0:28:17)`. Last line: `== all checks passed`

Checks from fix round 2:
- test_a_waiting_tick_does_not_retry_a_listener_whose_build_crashed now passes, unchanged. `_Morning.run_one` (run.py ~739-759) writes a failed `pipeline_runs` row (outcome "error") for a non-primary listener whose build raised a non-PipelineError in a tick, so `_due_after_wait` counts it as tried. The suite count is round 2's 2025 + 1.
- `_due_after_wait` now catches `SQLAlchemyError` and keeps the earlier due list. This closes round 2's second "Beyond the brief" item. The three database-error probes still pass.
- No regressions: the rerun-resumes probe (EI-6), flag-off probes, quiet-window probes and every other round 1 and 2 test pass. The only change in this fix round is in src/earbrief/run.py. No tests were changed.

Done when: every item is still proven by the tests listed in rounds 1 and 2, and all of them pass in this run.

Tests added: none this round.

Failures: none

Beyond the brief:
- Still open from round 2: if `write_run_best_effort` cannot write its row (lock timeout), the waiting tick retries that listener. This applies to the new "error" row too. Low risk.
- Still open from round 1: the README's "05:15 local" for a :45 zone should say 05:45. Minor doc error.
- The new outcome value "error" sits beside "global_spend_cap" in `pipeline_runs.outcome`. Nothing in src matches on it. Informational.
Notes: the suite took 28 minutes. No flakes.
