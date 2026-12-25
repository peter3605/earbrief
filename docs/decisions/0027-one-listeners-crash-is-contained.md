# 0027: One listener's crash is contained; only an unreachable database ends the run

Date: 2026-12-24. Story: EAR-B38. Spec: `docs/specs/run-concurrency.md`, "When a listener's run crashes".

## Context

A stage that fails in a known way raises `PipelineError` and costs only that listener. Anything else
(ffmpeg's plain `RuntimeError`, a bug) escaped `_Morning.run_one`, ended the morning run and
cancelled the listeners running beside it. The hourly tick already contained this, except for the
primary, and recorded no spend for it.

## Decision

- **Every unexpected `Exception` is contained, for every listener, in the morning run and the tick.**
  The primary is not special: its episode is already lost when it crashes, and ending the run only
  takes everyone else's with it.
- **The row and `daily_spend` hold what was really spent.** The rollback loses the stage in flight's
  spend, but the provider was paid, and both caps read `daily_spend` (EI-9).
- **A crash does not lose what was committed.** The run keeps the stages it finished, so stories
  built by a run that later crashed are not built again.
- **A lost connection costs one listener; an unreachable database ends the run.** After a crash of any
  kind the run rolls back and asks the database a trivial question, reconnecting once. If it answers,
  the crash is that listener's (`error`) and the run goes on. If not, the run ends as it does today
  (`status=failed stage=database`, exit 1), after any concurrent runs already going have finished.

## Options considered

- Every `OperationalError` ends the run (today). Rejected: deadlocks, lock timeouts and a dropped
  connection are all `OperationalError`, and each is one listener's problem.
- Contain everything, a dead database included. Rejected: every listener would then fail in turn, no
  row could be written, and the outcome line would not name the real cause.

## Revisit if

A database restart in the middle of a morning turns out to need waiting out, rather than one retry.
