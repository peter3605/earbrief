# EAR-B32b review report

Verdict: CHANGES
Summary: The code is sound and does what the brief asks. With the flag off, every path is the same as before: `plan=None`, `by_time_zone=False`, and the `--tick` commands return before they touch the database. With the flag on, the primary is protected and every query is scoped to one listener. Migration 0029 only adds a table. The changes needed are in the rollout. The apps-infra checklist leaves a CloudWatch alarm pointing at a job it removes, and the claim that a leftover 05:00 ET run is "harmless" is not true of the code as built.

Findings:
- [Blocker] docs/checklists/apps-infra/EAR-B32.md:81 (step 4). apps-infra `earbrief.tf:219` `earbrief-run-silent` watches `JobFailed{App=earbrief,Job=run}` (SampleCount < 1 for 26 hourly periods, missing data counts as breaching). Once `earbrief-run.timer` is removed, nothing publishes `Job=run`. About 26 h later the alarm goes to ALARM and stays there, and nothing checks whether ticks still run. The morning's silence watchdog is lost and a false page follows (EI-11 monitoring). Fix: add to the patch, as part of step 4, changing that alarm's dimension to `Job = "tick"` (it reports every hour). Update its `alarm_description` to say "the hourly tick has not reported for 26 hours". Add the tick and check-tick jobs to `earbrief_job_failed`'s description. Under Check, add "`earbrief-run-silent` is OK a day after step 4".
- [Should fix] src/earbrief/run.py:438 vs :465. `_tick_main` picks `due` before it takes the build lock. During the overlap the checklist allows (flag on, `earbrief-run.timer` still installed), `earbrief-job@run` and `earbrief-job@tick` start at the same instant. Both list every ET listener as due. The second waits up to `LOCK_WAIT` (20 min) and then either re-runs failed listeners (a second paid attempt, which decision 0015 rules out) or, if the first is still building, builds the same `(listener, D)` alongside it, with the no-lock alert. Its `mark_started` also clears the primary's `finished_at` (`_MARK_START`). So line 20's "harmless if it runs once more" is false. Fix: keep the early no-one-due exit. After `acquire_waiting`, run `due_listeners` and `shared_is_fresh` again, and return 0 (releasing the lock) if nobody is still due. Add a test: a tick started while another holds the lock, after that one published the primary, builds nobody and writes no `morning_runs`.
- [Should fix] docs/checklists/apps-infra/EAR-B32.md:10 and docs/checklists/after-merge.md (EAR-B32 line). Both say "any order is safe". Line 81 rightly says step 4 must come after step 3. Removing the ET timers while the flag is off leaves nothing to build the primary, because `--tick` does nothing until the flag is set. Fix: replace "Any order is safe" with "Steps 1-2 in any order; step 4 only after step 3 is deployed. Do steps 3 and 4 on the same day, outside 04:45-07:00 ET, so no 05:00 ET run or 06:00 ET check overlaps the hourly ones." Copy the same wording into after-merge.md. That rule also prevents the duplicate ntfy push (`check` at :00:00 and `check-tick` at :00:30).
- [Should fix] docs and README fixes:
  - docs/checklists/apps-infra/EAR-B32.md:11 says the deploy runs "migration 0028". Make it "0028 and 0029".
  - docs/checklists/apps-infra/EAR-B32.md:26 says "beside `first-episodes)`", which apps-infra does not have yet. Add "requires EAR-59.md applied first" (the `earbrief_timers` line also assumes it).
  - README.md:1229-1230 says the tick check names listeners "by id". It names them by `listeners.name`, as `check_published` does (`guards.py` `_missed_message`). Fix the wording.
- [Note] WINDOW_SLACK (now + 30 min) is sound. Today's window ends at midnight UTC after the date, up to 19 h after the 05:00 ET run, so this one is strictly tighter. Ingest starts after waiting for the lock (a job holds it for at most 15 min; the primary's tick is protected by the quiet window) plus sessionize and profile, so it normally runs well inside the 30 min. Anything fetched later falls into the next day's 48 h window and is not lost.
- [Note] delivery.py `record_shared_run` / run.py:595: `shared_stage_runs.finished_at` stores the tick's `now` (when it started), not when the stages finished. That is what lines the 180-minute comparison up with the hourly ticks (10:00 to 13:00 counts as fresh). The column name is misleading. A short comment would help.
- [Note] apps-infra `earbrief-job@.service` has `TimeoutStartSec=55min`, so an overrunning tick is killed before the next hour starts. The checklist's "systemd skips that hour's tick" therefore cannot really happen. A killed tick leaves its unfinished listeners for the check, as a killed run does today.
- [Note] audio cleanup now runs on every tick that builds someone, using the earliest local date in the tick. That is cheap and conservative.

Invariants checked: EI-3, EI-4, EI-6, EI-8, EI-9, EI-10 and EI-11 (code paths) all hold. EI-11 operationally (alarm and rollout order) does not hold until the checklist is fixed.
For the orchestrator: decision 0015 ("install, set the flag and remove the old timers in any order without a double build") and the spec's "Apps-infra" paragraph ("Any order is safe") make the same overstatement. Correct both to match the fixed checklist. I did not run `scripts/test.sh`. The tester's run ended `== all checks passed` (2018 passed).

## Round 2

Verdict: PASS
Summary: Every earlier finding is fixed. The round 1 recheck after the lock and the round 2 "error" row together close the double-build window, and they leave the primary's path and EI-6 resumes as they were.

Earlier findings:
- [Blocker] alarm: fixed. Part B moves `earbrief_run_silent` (apps-infra `earbrief.tf:219`, `earbrief-run-silent`) to `Job = "tick"`, with the new description and comment. It rewrites `earbrief_job_failed`'s description, and Check has the "OK a day after step 4" line. Part A has `tick` fall through to `publish 0`, so the alarm has a metric to watch.
- [Should fix] lock before the due check: fixed. `_tick_main` (run.py:461) calls `_due_after_wait` after `acquire_waiting` and returns 0 before `mark_started` if nobody is due, so `morning_runs` is left alone. The tester's probes run a real first tick inside the second tick's wait.
- [Should fix] rollout order: fixed in the checklist, after-merge.md:50, spec:110 and decision 0015:20. They all say steps 1-2 at any time, and the flag plus the ET timer removal together on one day outside 04:45-07:00 ET. The decision no longer calls a leftover ET timer harmless.
- [Should fix] docs: fixed. The checklist says "0028 and 0029" and names the EAR-59 dependency. README:1229 says "by name", and README:1217 now says 05:30 or 05:45.

Round 2 change (run.py):
- `_Morning.run_one` (:739-759): the new row only applies when `plan is not None` and the listener is not the primary. The primary and the flag-off path still re-raise, unchanged. Resume reads episode state, not `pipeline_runs`, and the row's `stage_ms` has no `cluster` key. So EI-6 resumes, `jobs.latest_built_date` (jobs.py:242), the cap and the tick check are unaffected. The row counts as a failure in `/admin/listeners`, which is correct.
- `_due_after_wait` (:525): it opens its own connection, so a `SQLAlchemyError` there leaves no broken transaction behind, and keeping the earlier due list is the EI-11-safe choice. The tick still builds the primary. The only cost is a possible repeat build, which is what happened before round 1.
- `tried` drops a primary that another run failed during the wait. That matches decision 0015 (one paid attempt per window), and a manual rerun still resumes it, because the rerun's `begun` comes after the failed row.

New findings:
- [Note] run.py:746: the "error" row records `tokens=0`, so a build that crashed after paid calls shows those calls as costing nothing in `pipeline_runs`. Before round 2 there was no row at all, so this is no worse. It would only matter if crashes become common.
- [Note] run.py:515: the `tried` query reads `pipeline_runs` across listeners, bounded by `finished_at >= begun`. It decides scheduling only and shows nothing to anyone (EI-4 not engaged). It scans a small table once per tick that builds someone.
- [Note] still open from round 1: the `shared_stage_runs.finished_at` naming note. Also from the tester: a row that `write_run_best_effort` fails to write (lock timeout) lets a waiting tick retry that listener. Both are low risk.

Invariants checked: EI-3, EI-4, EI-6, EI-8, EI-9, EI-10, EI-11 all hold.
For the orchestrator: none. I did not run `scripts/test.sh`. Tester round 3 ended `== all checks passed` (2026 passed).
