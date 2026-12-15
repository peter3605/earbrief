# EAR-44 test report (EAR-44a and EAR-44b)

Status: PASS
Suite: scripts/test.sh tests/test_cluster.py tests/test_cluster_threshold_eval.py tests/test_script_regression.py, 113 passed, 0 skipped, 0 failed (27 deselected: live `script_regression`, opt-in). Last line: `== all checks passed`. Neighbours (test_run, eligibility, follow_up, candidates, private_items, replay, metrics, grounding, script): 487 passed, `== all checks passed`.

Done when (44a):
- sample writes three files, 198 rows, every bin, no summary column, empty labels at sampling: proven by test_sample_writes_the_three_files_from_the_database, test_pairs_csv_has_no_summary_column_and_empty_labels; committed file checked by new test_the_committed_sample_holds_only_what_the_spec_allows (198 rows, 18 per bin, spec columns only, bin matches similarity)
- No private item, no same-origin pair: test_candidate_pairs_are_cross_origin_public_items_within_48_hours (listener item, email source, alias, credit). Real sample re-checked by me, read-only through the module (`SHOW transaction_read_only` = on): 253 items, 0 private/email, 0 same-origin (alias-mapped) pairs, 0 over 48 h, outlets/headlines/similarities all match the snapshot
- Worksheet every pair once, shuffled, no similarity or bin: test_the_worksheet_has_every_pair_once_shuffled_and_no_similarity_or_bin; worksheet is git-ignored (var/)
- Non-`_snapshot` URL exits 2 without connecting: test_a_url_not_ending_snapshot_exits_2_without_an_engine (create_engine patched to fail); plus no env fallback, read-only engine args, and new test_the_snapshot_transaction_is_set_read_only
- cluster_in_memory equals cluster(): test_in_memory_clustering_equals_cluster_on_a_two_day_fixture, and new test_in_memory_clustering_equals_cluster_on_a_random_four_day_fixture (3 seeds, 40 items, mixed trust and summary length so the canonical moves, alias and credits, thresholds 0.78/0.86/0.92)
- choose_threshold and metrics, each branch: test_choose_threshold_* (clear, each close rule, boundaries, lowest edge, none), test_weighted_precision_*, metrics command tests
- Narrowed suite passes: see Suite

Done when (44b):
- Default 0.92, env override works: test_threshold_comes_from_the_environment (0.9 override, 0.92 unset)
- recluster.md exists with all rows; reproduced byte-identical by re-running recluster into a scratch dir (31 s). Does the move match the labels? Direction yes (co-clustered `different` 8 -> 0, multi-source 154 -> 47), but the ratio is not shown: `same` 73 -> 0 also drops 100%, because every labelled pair is below 0.92. README says so plainly
- labelling.md, metrics.md, README: metrics.md reproduced identically from pairs.csv; labelling.md numbers checked against var/eval/labels-A/B.csv (193 agreed, final equals the agreed label on all 193; 5 settled: 4 different, 1 same; 135/63). No summaries, listener ids or emails in eval/cluster_pairs/ (new committed-files test)
- Narrowed suite incl. test_script_regression.py passes: see Suite

Tests added:
- tests/test_cluster_threshold_eval.py: random four-day equivalence of cluster_in_memory and cluster() at three thresholds; SET TRANSACTION READ ONLY runs on the snapshot connection; committed eval/cluster_pairs files hold only the spec's columns and keys, valid labels, no email address or listener field

Failures: none

Beyond the brief:
- Medium (decision for Peter, EI-1): at 0.92 multi-source stories fall 154 -> 47 (-69%) in the snapshot window, while precision at or above 0.92 is unmeasured (assumed). The labels cannot show 0.92 beats 0.90; the step comes only from the "close" rule
- Nit: README says the call is close partly because "the 0.90 bin holds only 18 pairs"; 18 is above the 15-pair rule. The rule that fired is P(0.88) = 0.930 >= 0.93 (metrics.md is correct)
- Low: recluster's first day starts with no stories from before --from, unlike production; affects only the first window's aggregates

Notes: snapshot read only through `eval.cluster_threshold.snapshot_connection` (read-only session and transaction); no test or scripts/test.sh run pointed at it; labels and threshold untouched.
