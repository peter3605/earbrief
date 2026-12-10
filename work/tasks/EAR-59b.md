# EAR-59b: Account for the in-flight stage's spend when a first-episode job fails unexpectedly

Story: https://www.notion.so/42c074d920fe8160b92bd8bb3293d086
Depends on: EAR-59 (done)

## Goal
When a first-episode job's run raises an unexpected error, the money spent so far, including the
spend of the stage that was rolled back, still lands in `daily_spend`. Today only a timeout does
this, so the per-listener and global spend caps can undercount after a bug (EI-9).

## Context to read
- `docs/specs/first-episode-jobs.md`, steps 8 to 11: step 11 is the new contract.
- `src/earbrief/jobs.py`, `_run_job` (the `except (JobTimeout, TimeoutError)` and
  `except Exception` branches), `_earlier_spend` and `_account_for_timeout`: the timeout path is
  the pattern to reuse.
- `tests/test_jobs.py`, `test_a_timeout_after_committed_stages_counts_the_runs_whole_usage_once`:
  the pattern for the new test (an independent full run as the expected figure).
- `work/reports/EAR-59-review.md`: the note that raised this.

## What to build
- In `_run_job`'s `except Exception` branch, after the rollback, account for the run's spend
  through the same helper the timeout uses, with `outcome = 'error'` for the `pipeline_runs` row.
  Generalise the helper (for example an `outcome` argument, and a name that fits both callers);
  do not duplicate it.
- Everything else on that path stays: the job is set `failed` / `error`, the error is logged by
  exception type only (no message, EI-8), and the runner returns 1.
- If the accounting itself raises, it is logged and the job is still settled and 1 still returned
  (the helper is already best effort; keep it that way).
- The absolute `daily_spend` write (earlier + the run's usage) is accepted as is; do not change
  it to an increment.
- No new setting. No change to `run.py`, `pipeline.py` or the morning run.

## Out of scope
- Retrying failed jobs, alerts on the error path beyond what exists, the review's other notes.
- Changing the timeout path's behaviour (only its helper's name and signature may change).

## Done when
- [ ] A job whose run raises an unexpected exception (say `RuntimeError`) in a stage after earlier
      stages committed, and after the stage in flight used tokens or characters, ends with
      `daily_spend` = its value before the job + the run's whole usage (stage in flight included,
      nothing counted twice), one `pipeline_runs` row with `outcome = 'error'` carrying that usage,
      the job `failed` / `error`, and `run_next` returning 1. Checked by a new test in
      `tests/test_jobs.py` that raises in at least two different stages (one where the stage in
      flight used characters) with a non-zero earlier `daily_spend`, compared against an
      independent figure as in the timeout test.
- [ ] If the accounting write fails (for example the helper's database call raises), the job is
      still `failed` / `error` and `run_next` still returns 1. Checked by a test.
- [ ] The error path's log and stderr hold no exception message, feed token or email (EI-8),
      checked by an assertion in the new test (raise with a message containing a marker string
      and assert it is absent).
- [ ] Every existing test in `tests/test_jobs.py` passes unchanged, the timeout tests included.
- [ ] `docs/specs/first-episode-jobs.md` step 11 matches the code (no README change expected;
      add one only if README describes job outcomes).
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
None.

## Paid calls
None.

## Invariants
- EI-9: the point of the task: spend from a failed job counts against the caps.
- EI-8: no exception message or secret in logs.
- EI-11: no new settings; a job that does not fail behaves exactly as today.
- The morning run is untouched, so the primary listener's episode cannot be affected.
