# EAR-B38 CI fix implementation report

Status: DONE
Summary: The hanging test now reads `spend_so_far` through its own `conn`. A second test, hidden
behind the hang, failed for the same reason (its fake connection cannot run SQL) and is fixed the
same way. Test setup only; no assertion changed.

Files changed:
- tests/test_fallback.py (changed): `run.spend_so_far` reads through the test's `conn`
- tests/test_profile.py (changed): same, in `test_the_daily_run_updates_the_profile_before_the_pipeline`
  (takes the `conn` fixture). It failed with `['sessionize', 'profile']`, missing `pipeline`, `row`.

Done when:
- Test ends and passes, assertions unchanged: test_fallback.py, 15 passed
- Every listed file run to the end: fallback, audio_cleanup, waitlist_probes,
  local_segment_listeners, profile, guards, jobs, jobs_more all pass
- Other `_main` callers, run but not edited (some are EAR-B39's): run_crash, run_crash_more,
  run_concurrency, run_concurrency_more, build_order_run all pass

Tests: scripts/test.sh in groups with the EAR-B39 changes in the tree, 238 passed, 0 skipped,
0 failed. Last line of the final run: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief:
- Two runs outlasted their tool timeout (about 17 minutes each by the clock) and I stopped them:
  profile + guards (before the final runs), and jobs. Neither showed a waiting lock. The jobs run
  was still progressing, with 16 tests done, ffmpeg running and little CPU used. Both passed on
  a rerun (25 s and 129 s). Cause not established; a slow or sleeping machine is my guess.
- Both were run with a tool timeout under 600 s, and moved to the background when it passed.
- Not run at HEAD without EAR-B39, so the CI commit itself needs a green CI run to confirm.
Questions for the orchestrator: none
