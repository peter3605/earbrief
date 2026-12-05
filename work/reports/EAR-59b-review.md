# EAR-59b review report

Verdict: PASS
Summary: The `except Exception` branch of `_run_job` now rolls back, then sends the run's whole usage
through the timeout's helper, renamed `_account_for_failed_run` and given an `outcome` argument. The job
is still settled `failed` / `error` and the runner returns 1, even when the accounting raises. The change
is small and does what the brief asks. The tests run the real path, check against an independent
reference run, and cover a raise in the script stage, at TTS and inside a TTS provider call.

Findings:
- [Note] src/earbrief/jobs.py:416-432: the timeout branch does not wrap its helper call in try/except,
  but the error branch now does. In the timeout branch, a raise from outside the helper's own guard
  (`config.spend.cents`, `RunRecord`) would leave the job `running` until `sweep_stale` catches it.
  The brief says the timeout path must not change, so this is not a finding against the task.
- [Note] src/earbrief/jobs.py:487-488: the helper's docstring says "the job is already settled as
  failed", but both callers run `_finish` after the helper. This was already true before the change.
  It is wording only.
- [Note] src/earbrief/jobs.py:449-450: if the `daily_spend` write fails, the helper logs
  "job spend not recorded: <Type>". The caller's guard logs the same text if `RunRecord` or the
  cost calculation raises. The two cases look the same in journalctl, which is harmless. Both log
  only the exception type (EI-8).
- [Note] `pipeline_runs.outcome` is free text with no CHECK constraint. Its readers
  (`listener_report.py` counting `outcome <> 'published'`, `metrics.py`) need no change for 'error'.
  An 'error' row now counts as a failed run in the admin listener view, which is correct.

Invariants checked:
- EI-9: holds. Spend from a failed job now lands in `daily_spend`. The absolute write is safe
  because the episode-build lock keeps the morning run from writing at the same time.
- EI-8: holds. Only exception type names are logged, and marker, email and feed token are checked
  as absent from stdout, stderr and the log.
- EI-11: holds. No new setting, `run.py` and `pipeline.py` are untouched, and a test shows a
  successful job writes no error or timeout row.
- EI-3: holds. The tests make no provider calls (fake TTS and replayed replies).

Checks: I ran `scripts/test.sh tests/test_jobs.py`: 59 passed, last line `== all checks passed`.
The tester's full run is in EAR-59b-test.md.
Spec: `docs/specs/first-episode-jobs.md` step 11 matches the code.
For the orchestrator: consider a follow-up to give the timeout branch the same outer guard as the
error branch, so a raise while building the run row cannot leave a job `running` until the stale
sweep.
