# EAR-47 test report (round 2, after fix round 1)

Status: PASS
Suite: scripts/test.sh tests/test_run_costs.py tests/test_cluster_threshold_eval.py, 57 passed, 0 skipped, 0 failed
Last line: `== all checks passed`

Done when:
- eval prints aggregates on the snapshot; pure function tested: proven by test_median_p90_and_max,
  test_shared_and_per_listener_stages_are_separated, test_a_day_with_two_listeners_is_counted_as_such,
  test_shared_ms_and_p90_ignore_runs_that_reused_the_shared_stories,
  test_main_prints_aggregates_only_from_the_loaded_rows. Re-ran the command read-only on the snapshot
  from the CLI: aggregates only; every README number and the per-listener stage list (script, tts,
  publish, local, sessionize, profile; no `rank`) match its output.
- Round-1 failure fixed: render() prints "no run reused another's" only when reused_shared == 0;
  test_the_report_does_not_say_no_run_reused_when_some_did now passes, unchanged.
- Fix-round extras proven: empty stage_ms counted apart (test_a_run_with_no_stage_times_is_not_counted_
  as_reusing_the_shared_stories); no finished_at left out of run time
  (test_a_run_with_no_finished_at_is_left_out_of_run_times); NULLs through load_rows (added below).
- README section with numbers, gap, implied defaults: present, gap named plainly, defaults marked as
  one-listener data; arithmetic checked (1,038 + 9 x 117 = ~2,100 s; 10 x 19.86 = 199 cents).
- Code defaults: none changed (no diff under src/ or box/); GLOBAL_DAILY_SPEND_CENTS stays unset
  (no cap), README proposes 250 for Peter. Round 1 ran tests/test_run_concurrency*.py unchanged and green.
- Brief's test command passes: last line above.

Tests added:
- tests/test_run_costs.py: test_load_rows_keeps_a_null_finish_and_null_stages_apart (NULL total_ms,
  stage_ms, tokens and cost from the query reach aggregate() as unfinished / no stages, not as reuse).

Failures: none

Beyond the brief: none new.
Notes: the snapshot was touched only by `uv run python -m eval.run_costs --snapshot-url ...`,
read-only; no test or scripts/test.sh run pointed at it. pytest took 2 s for these two files.
