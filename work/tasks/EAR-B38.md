# EAR-B38: One listener's crash never costs another their episode

Story: https://app.notion.com/p/440074d920fe81d3a97ffcb9d96f8024
Depends on: none

## Goal
An unexpected exception while building one listener's episode costs only that listener. Today it ends
the morning run and cancels the listeners building beside it, and its spend is not recorded.

## Context to read
- `docs/specs/run-concurrency.md`, "When a listener's run crashes": the contract for this task.
- `docs/decisions/0027-one-listeners-crash-is-contained.md`: why, and what a lost connection does.
- `docs/DESIGN.md` §18.7, §18.8 and §11: caps, order of the run, reliability.
- `src/earbrief/run.py`: `_run_morning`, `_built_stories`, `_note_tick_stories`, `_Morning.run_one`,
  `run_concurrently`, `_run_listener`.
- `src/earbrief/worker/pipeline.py`: `run_pipeline`. Its `result` is local, so a crash loses it.
- `src/earbrief/jobs.py`: `_earlier_spend`, `_account_for_failed_run` and their caller: the pattern
  for recording spend after a rollback.
- `tests/test_run_concurrency.py`, `tests/test_run_concurrency_more.py`, `tests/test_delivery_tick.py`,
  `tests/test_delivery_tick_probes_more.py`: existing helpers and crash tests.
- `README.md`: "With more than one listener" (near the top) and the run/outcome text in the
  operations section.

## What to build
The six steps of the spec section, for both the morning run and the tick, replacing the
tick-only containment in `run_one`.

- The run's budgets, start time and earlier spend must be known to the code that contains the crash.
  Reading earlier spend is part of the listener's run: if it fails, that is a contained crash too.
- `run_pipeline` needs a way to hand its partial `PipelineResult` to the caller on an unexpected
  exception (for example an optional result object to fill in). Its behaviour for existing callers,
  and what `PipelineError` carries, stay the same.
- `cluster` enters `stages_run` only after its checkpoint has committed.
- Share the `daily_spend` write with `jobs._account_for_failed_run` rather than copying the SQL. Put
  the shared helper where neither module needs a new import cycle (`guards.py` or `runs.py`). Jobs'
  behaviour does not change; `tests/test_jobs_more.py` patches `jobs._account_for_failed_run`, so
  that name stays.
- `run_concurrently`: no `Exception` from one listener's task may cancel the group.
- No new setting.

If the new code itself fails, the primary's episode is unaffected: containment runs only after a
listener's run has already crashed, and every step in it is best effort.

## Out of scope
- Retrying a crashed listener in the same run, and a new alert for crashes (the 06:00 check names
  listeners with no episode).
- Changing how `PipelineError` failures, the global cap or first-episode jobs behave.
- The order listeners run in (EAR-B39).

## Done when
- [ ] Listener 2 of 4 raising `RuntimeError` at `LISTENER_CONCURRENCY` 1 and at 2: the other three
      publish; listener 2 has one `pipeline_runs` row with outcome `error`; exit status 1 and last
      line `status=failed stage=error listener=<name>`. At 2, the crash happens while a sibling is
      still building, and the sibling still publishes.
- [ ] The crashed run's row and `daily_spend` hold the tokens and characters really used, including
      a stage that was rolled back, on top of what an earlier run that day had spent, counted once.
- [ ] The primary raising before the stories exist: the next listener builds them, all others
      publish, last line `status=failed stage=error`, exit 1. The same in a tick.
- [ ] The primary raising after `cluster` committed (for example in publish, as ffmpeg does): the
      stories are not built again (normalize and cluster run once) and `morning_runs.stories_built_at`
      is set. A crash in `cluster` before its commit does not count as built.
- [ ] A rerun of the date after a crash publishes the crashed listener from its last checkpoint and
      leaves the others' episodes unchanged (EI-6).
- [ ] The log holds the exception's type and not its message: a test raises with a marker string and
      finds it in neither the log nor stdout/stderr.
- [ ] An `OperationalError` with the database still answering is contained as `error`; a really
      terminated backend (`pg_terminate_backend` on the listener's own connection) costs that
      listener only; with the database unreachable the run ends `status=failed stage=database`,
      exit 1. Covered in the sequential and the concurrent phase.
- [ ] A failure in the spend write or the row write does not stop the next listener.
- [ ] Existing tests pass unedited. If one asserts that a crash escapes the run, stop and report it.
- [ ] README updated: "With more than one listener", and wherever it describes a failed run or the
      `error` outcome.
- [ ] `scripts/test.sh tests/test_run.py tests/test_run_concurrency.py tests/test_run_concurrency_more.py
      tests/test_delivery_tick.py tests/test_delivery_tick_probes.py tests/test_delivery_tick_probes_more.py
      tests/test_jobs.py tests/test_jobs_more.py tests/test_shards.py` plus any new test file passes.
      If that cannot finish in one 10-minute call, split it into two or more foreground calls and
      quote each last line.

## After merge (Peter)
Merge after 07:00 ET. The next morning's log should look as it does today when nothing crashes.

## Paid calls
none

## Invariants
- EI-4: the log names the listener id only; the outcome line's listener name is as today.
- EI-6: reruns resume; published episodes are untouched.
- EI-8: no exception message in the log.
- EI-9: spend that was paid for counts toward both caps.
- EI-11: with nothing crashing, the run behaves exactly as before.
