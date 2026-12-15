# EAR-44f test report (fix round 1)

Status: PASS
Suite: scripts/test.sh tests/test_cluster.py tests/test_cluster_threshold_eval.py tests/test_script_regression.py tests/test_eligibility.py, 157 passed, 0 skipped, 0 failed (27 deselected). Last line: `== all checks passed`. ruff check, ruff format and alembic passed first.

Done when:
- Default 0.86, env override works: proven by tests/test_cluster.py::test_threshold_comes_from_the_environment (DEFAULT_THRESHOLD = 0.86 at src/earbrief/cluster.py:53)
- choose_threshold / render_metrics, never "Recommended": proven by the five choose_threshold tests, test_render_metrics_reports_the_pick_and_the_threshold_in_use, and test_metrics_cli_help_does_not_promise_a_recommendation, which now passes (help reads "precision, recall and the lowest threshold reaching 0.95", eval/cluster_threshold.py:801-803). `grep -i recommend` over src, eval, README.md finds nothing.
- metrics.md regenerated, recluster.md 0.82 vs 0.86: proven by test_committed_metrics_md_is_what_the_metrics_command_makes_now and test_committed_recluster_md_compares_0_82_with_0_86. pairs.csv, population.json, labelling.md still byte-identical.
- grep "0\.92": rechecked; only bin edges, "not sampled above 0.92" and the Decision section's history of the dropped close step.
- Decision section, README, DESIGN.md: unchanged since round 1, where they were checked against the brief by reading the diff.
- Narrowed suite passes: proven by the run above.

Tests added: none this round.
Failures: none
Beyond the brief: none
Notes: Recluster against the snapshot was not rerun by me (snapshot rules); committed figures 154 -> 110 match the brief.
Round 1 FAIL (CLI help said "recommended threshold") is fixed; the test added then, test_metrics_cli_help_does_not_promise_a_recommendation, now passes.
