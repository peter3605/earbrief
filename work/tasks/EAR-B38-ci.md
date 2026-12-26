# EAR-B38 CI fix: a test that hangs after the crash containment

Story: https://app.notion.com/p/440074d920fe81d3a97ffcb9d96f8024
Depends on: EAR-B38 (committed, 58e4efb)

## Goal
CI's `check` job on 58e4efb has run for over an hour without ending, and `ci-gate` timed out waiting
for it. `tests/test_fallback.py::test_every_provider_down_publishes_nothing_and_pushes_an_alert`
hangs: `run_one` now calls `spend_so_far` on the run's own connection, which waits on a lock the
test's open transaction holds on `daily_spend`. In production nothing holds such a lock, so the
code is right and the test's setup is out of date.

## Context to read
- `work/reports/EAR-B39-impl.md`, "Questions": the stack dump's result.
- `tests/test_fallback.py`: that test. It already moves the pipeline, `sessionize_best_effort` and
  `write_run_best_effort` off the second connection "for the same reason".
- `src/earbrief/run.py`: `run_one`, `_record_crash_spend`.

## What to build
- In that test, make `run.spend_so_far` read through the test's own `conn` (call the real function
  with it; do not return a made-up value). Keep every assertion as it is.
- Find any other test with the same hang: every test file that calls `run._main` or
  `run_command._main` while a test transaction holds locks. At least `test_fallback.py`,
  `test_audio_cleanup.py`, `test_waitlist_probes.py`, `test_local_segment_listeners.py`,
  `test_profile.py`, `test_guards.py`, `test_jobs.py`, `test_jobs_more.py`. Run each; fix the same
  way if it hangs.

## Out of scope
- `src/`. The uncommitted EAR-B39 changes in the working tree: leave them as they are, and do not
  edit a file EAR-B39 changed (`git status` lists them); report it instead.

## Done when
- [ ] The test ends and passes, with its assertions unchanged.
- [ ] Every file listed above has been run to the end and passes, or is reported.

## Running the checks
`caffeinate -i scripts/test.sh <paths>`, foreground, one run at a time, one or two files a run. If a
file passes 5 minutes, suspect a hang: look for a waiting lock before running it again. Put
`FRESH_DB=1` in front after a killed run.

## After merge
Nothing.

## Paid calls
None.

## Invariants
None touched: test setup only.
