# EAR-44b implementation report

Status: DONE
Summary: DEFAULT_THRESHOLD is now 0.92 (docstring names EAR-44 and parent linking). Recluster run once on the snapshot (about 26 s); labelling.md written; metrics.md regenerated (unchanged); README updated.

Files changed:
- src/earbrief/cluster.py (changed): default 0.92, docstring
- tests/test_cluster.py (changed): default expectation 0.92
- eval/cluster_threshold.py (changed): docstring example --new 0.92
- eval/cluster_pairs/recluster.md, labelling.md (new); metrics.md regenerated, no change
- README.md (changed): CLUSTER_THRESHOLD row, EAR-44 subsection (metrics table, choice, recluster, example)

Done when:
- threshold 0.92 by default, env override works: tests/test_cluster.py::test_threshold_comes_from_the_environment
- recluster.md: stories 3518 -> 3775, multi-source 154 -> 47, mean count 1.06 -> 1.01, same pairs co-clustered 73 -> 0, different 8 -> 0. Direction matches the labels, but all labelled pairs lie below 0.92, so both drop to 100%; there is no proportional difference to show.
- labelling.md, metrics.md, README: done; no item text, summaries or listener data.
- Narrowed suite last line: `== all checks passed` (108 passed, 27 deselected)

Tests: scripts/test.sh tests/test_cluster.py tests/test_cluster_threshold_eval.py tests/test_script_regression.py, 108 passed, 27 deselected, 0 failed
Migrations: none
Paid calls: none (script-regression replay did not break; record-replies not run)
Tests whose expected result changed: test_threshold_comes_from_the_environment: default is now 0.92 (brief). The parametrized explicit-threshold test was left alone.
Deviations from the brief: none
Questions for the orchestrator: none (the "Needs Peter" entry for confirming 0.92 is yours to write; 0.92 raises single-source stories from 3518-154 to 3775-47 in the snapshot window).

## Fix round 1

Both "Should fix" items from work/reports/EAR-44-review.md done, docs only:
- README.md (~763): the rule that fired is now stated (precision 0.930 at 0.88, at or above 0.93, so 0.92 is taken); the 18-pair remark is context, not a rule.
- eval/cluster_pairs/README.md: labels are final (135 same, 63 different); added one line each for labelling.md, metrics.md and recluster.md (`--old 0.82 --new 0.92`).

Tests: `scripts/test.sh tests/test_cluster_threshold_eval.py`, 45 passed, 0 failed. Last line: `== all checks passed`
