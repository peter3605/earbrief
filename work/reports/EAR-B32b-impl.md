# EAR-B32b implementation report

Status: DONE
Summary: Flag-gated hourly tick (`worker --tick`) builds each listener at 05:00 local with their local date; `check-published --tick` names missed listeners at 06:00 local in one push. Shared-stage freshness lives in a new `shared_stage_runs` table, so `morning_runs` stays the primary's. Flag off changes nothing (EI-11).

Files changed:
- src/earbrief/delivery.py (new): config, due/missed listeners, job date, shared-stage record
- migrations/versions/0029_shared_stage_runs.py (new): additive table
- src/earbrief/run.py, worker/pipeline.py, cluster.py, script.py (changed): tick, `window_end`, per-listener dates, primary-first isolation
- src/earbrief/guards.py (changed): `--tick` check; src/earbrief/jobs.py (changed): local date for jobs
- src/earbrief/web/app.py (changed): `posted_zone` `missing` arg; account route 400
- tests/test_delivery_tick.py (new), tests/conftest.py, tests/test_time_zones_probes.py (changed)
- box/docker-compose.box.yml (tick, check-tick; no flag), README.md, docs/shared-box.md (changed)

Done when:
- Flag off, `--tick` and check: test_flag_off_* tests
- Due times (LA, London, Auckland, Kiritimati/Honolulu): test_los_angeles_*, test_london_*, test_auckland_*, test_kiritimati_* (two)
- Rerun and resume: test_a_rerun_changes_nothing_and_a_failed_episode_resumes
- Shared reuse/refresh/clamp: test_shared_stages_run_for_the_primary_*, test_the_refresh_is_clamped_*
- Window ends at now: test_a_story_published_after_now_is_never_a_candidate, test_the_story_window_follows_each_ticks_now
- Quiet window and latest_built_date: test_a_tick_without_the_primary_never_ends_the_primarys_quiet_window
- Tick check: test_an_la_listener_..._1430_not_1330, late-starter, one-push tests
- Jobs dates: test_a_job_is_dated_yesterday_before_0500_local_*, test_a_job_with_the_flag_on_*
- Primary survives failure/bad zone: test_the_primary_publishes_when_another_listener*
- Account POST 400: test_account_empty_and_missing_zone_are_400_and_change_nothing (tests/test_time_zones_probes.py)
- Compose, docs: test_the_box_compose_has_the_two_hourly_services_and_sets_no_flag; README, shared-box.md

Tests: scripts/test.sh, 1998 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`
Migrations: 0029: adds `shared_stage_runs(finished_at, episode_date)`; downgrade tested.
Paid calls: none
Tests whose expected result changed: the missing-field case of the old `test_account_empty_zone_is_400_and_missing_saves_et`: now 400 with the zone unchanged (stricter), renamed.
Deviations from the brief:
- Chose a new table over columns on `morning_runs`: a London tick at 05:00Z carries the ET date, so writing `finished_at` there would end the quiet window early. Only primary-inclusive ticks write `morning_runs`, so `latest_built_date` still names a date with stories.
- Real `worker` ticks end the story window at now + 30 min (`WINDOW_SLACK`): items without `published_at` are dated by `fetched_at`, which is after the tick starts. Injected-`now` tests use no slack.
- `worker --date D` with the flag on is still the dated classic run (every started listener), not a tick; `--tick` with `--date` is rejected.
- A non-PipelineError failure of a non-primary listener is logged by id, skipped, and makes the tick exit 1.
Questions for the orchestrator: none

## Fix round 1

Fixed "Should fix" item 1 only (build lock taken before the due check is final).

- `src/earbrief/run.py` `_tick_main`: the cheap early exit stays before the lock. After `jobs.acquire_waiting` (and the no-lock alert) a new `_due_after_wait` works out again who is due (`delivery.due_listeners`) and whether the shared stages are fresh (`shared_is_fresh`). If nobody is still due, the tick logs and returns 0 before `mark_started`, so `morning_runs.finished_at` is not touched. The `_TickPlan` is now built from the rechecked list.
- A listener another run attempted while this tick waited is dropped even if it failed: `_due_after_wait` also drops any `(listener, date)` with a `pipeline_runs` row finished since the tick began waiting. Without this a failed listener is still "due" and would get a second paid attempt. A later tick (a rerun) still resumes a failed listener, as the spec says (EI-6). A database error during the recheck keeps the earlier answer, so the morning's episode never waits on it (EI-11).
- Test `test_a_tick_that_waited_on_the_lock_builds_nobody_the_first_one_already_tried` (tests/test_delivery_tick.py): primary plus a second ET listener whose build fails. The first tick publishes the primary and fails the other (exit 1). The second tick is given the stale due list from before the first (patched first `due_listeners` call), and the lock wait is simulated by bumping the first tick's `pipeline_runs.finished_at` into the wait. It exits 0, makes no further pipeline call (one attempt each), `morning_runs.finished_at` is unchanged and `pipeline_runs` still has 2 rows.
- No other files changed; no existing test's expected result changed. No migration, no paid calls.

Full suite (scripts/test.sh), last line: `== all checks passed`.

## Fix round 2

Status: DONE

Changes, in src/earbrief/run.py only:
- `_Morning.run_one`: the non-PipelineError branch (non-primary listener in a tick) now writes a failed `pipeline_runs` row (outcome "error", via `write_run_best_effort`) for that listener and date, so `_due_after_wait` sees the attempt. A later real rerun is unchanged: the failed row is the same kind a PipelineError leaves, so the listener resumes (EI-6).
- `_due_after_wait`: catches `SQLAlchemyError` instead of `OperationalError`; on error it keeps the earlier due list.

No test changes.

Tests: subset (`tests/test_delivery_tick.py tests/test_delivery_tick_probes.py`) passed, including the crashed-build probe. Full `scripts/test.sh`, last line: `== all checks passed`
