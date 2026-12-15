# EAR-47 implementation report

Status: DONE (the story's bar is not met; see the gap. Orchestrator blocks it as expected.)
Summary: `eval/run_costs.py` aggregates `pipeline_runs` on the snapshot through the shared guard
(imported from `eval.cluster_threshold`, not copied). The README has the measured section, the gap
and the implied defaults. No code default changed.

Files changed:
- eval/run_costs.py (new): pure `aggregate`/`render` on `RunRow`s, read-only `load_rows`, CLI
- tests/test_run_costs.py (new): spreads, shared vs per-listener split, two-listener day, report, guard
- README.md (changed): "Measured cost and run time (EAR-47)" section; the GLOBAL_DAILY_SPEND_CENTS row now points to it

Measured (snapshot: 10 days, 10 runs, all published, 1 listener, 1 run/day; median / p90 / max):
- shared time: ingest 2.9/3.1/3.4 s, normalize 653/727/913 s, cluster 4.6/4.9/4.9 s; summed 661/734/921 s
- per-listener time (script, tts, publish, ...): 79/87/117 s; whole run 740/820/1038 s
- tokens 114,676/122,255/127,035; TTS chars 6,191/6,750/6,869; cost 19.86/22.35/23.01 cents
- Cost is one total per run, so shared vs per-listener cost cannot be split with one listener.

Gap: 10 days (bar 7 met) but 0 days with a second listener (bar 3). Marginal cost and time of a
second listener, shared-stage reuse and concurrency effects are unmeasured.

Implied defaults (README, marked as one-listener data): MAX_ACTIVE_LISTENERS keep 10 (about 2,100 s
for ten listeners at concurrency 1); LISTENER_CONCURRENCY keep 1 in code / 2 on the box;
GLOBAL_DAILY_SPEND_CENTS proposed 250 for Peter (unset in code, EI-11).

Done when:
- eval prints aggregates on the snapshot; pure function tested: ran once on the snapshot; tests/test_run_costs.py
- README section with numbers, gap, defaults: README.md section above
- Code default changes more conservative: none changed; GLOBAL cap still unset
- Tests pass: below

Tests: scripts/test.sh tests/test_run_costs.py tests/test_cluster_threshold_eval.py, 51 passed, 0 skipped, 0 failed
Last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none. The snapshot was reached only by the module, URL on the command line; no ids, rows or dates are in the repo or this report.
Questions for the orchestrator: none. Peter to decide whether to set GLOBAL_DAILY_SPEND_CENTS=250.

## Fix round 1

- `render()` prints "every run built the shared stories ... no run reused another's" only when `reused_shared == 0` (eval/run_costs.py). Fixes the failing test.
- A run with empty `stage_ms` (first-episode jobs) is counted in `no_stages`, not in built/reused or the per-listener sum; the report says so.
- A run with no `finished_at` has `total_ms=None`, is left out of whole-run time and counted in `unfinished`; the report says so.
- README per-listener row now lists only recorded stages and notes no run recorded `rank`. No numbers changed (snapshot has no such runs), so no re-run of the eval was needed.
- Tests added in tests/test_run_costs.py: no-stages run, unfinished run.

Tests: scripts/test.sh tests/test_run_costs.py tests/test_cluster_threshold_eval.py, 56 passed, 0 skipped, 0 failed
Last line: `== all checks passed`
Tests whose expected result changed: none

## Fix round 2

README only (Measured cost and run time section, and the `GLOBAL_DAILY_SPEND_CENTS` table row, now says 300). Implied defaults redone with the primary outside the ten-listener cap: 1,038 + 10 x 117 = 2,208, about 2,210 s (about 39% spare); cost 11 x 19.86 = about 218 cents median, 11 x 23.01 = about 253 at the measured max; proposed cap 300 (about 15% headroom over 253), still for Peter; decision 0008 overshoot noted (up to `LISTENER_CONCURRENCY` x 33 cents, 2 x 33 on the box); "added at most 117 s on the measured days". Added the reviewer's note that the 117 s includes `local`, so it overstates a later listener.
Arithmetic check: your figures agree with the README's measured numbers; no corrections.
Tests: scripts/test.sh tests/test_run_costs.py, 12 passed, 0 skipped, 0 failed
Last line: == all checks passed
