# EAR-44b: Set the clustering threshold from the labels and check it by re-clustering (part of EAR-44)

Story: https://www.notion.so/429074d920fe819aa968fd8041117b0f
Depends on: EAR-44a (built, not yet committed; its files are in the working tree)

## Goal
`DEFAULT_THRESHOLD` becomes the value the labelled sample supports under Peter's rule, with the
numbers in the README and a re-clustering of the snapshot days showing what the change does.

## Context to read
- `work/PLAN.md`, "Ninth run": the snapshot rules and EAR-44's rules. Binding.
- `docs/specs/cluster-threshold-eval.md`, sections `metrics`, `recluster`, Labels.
- `docs/decisions/0023-cluster-threshold-from-labels.md`.
- `work/reports/EAR-44a-impl.md`: what the tooling does and its options.
- `eval/cluster_pairs/`: `pairs.csv` now has final labels; `metrics.md` was produced by
  `uv run python -m eval.cluster_threshold metrics`.
- `src/earbrief/cluster.py` lines 18 and 52; `README.md` lines ~505-530 (Stage 3 and the settings
  table) and the "Clustering-threshold eval (EAR-44)" subsection; `tests/test_cluster.py` line 250.

## The choice (made by the orchestrator; do not revisit)
Labels: two blind labellers agreed on 193 of 198 pairs (97.5%); the orchestrator settled 5 (4 to
`different`, 1 to `same`; analysis or a distinct follow-up beside a news report is `different`).
Weighted precision first reaches 0.95 at **0.90** (1.000, 18/18 in that bin); it is 0.930 at 0.88
and the 0.90 bin has only 18 pairs, so the choice is close and Peter's rule takes the higher one:
**`DEFAULT_THRESHOLD = 0.92`**. Raising it is the conservative direction (fewer false merges).
Peter is asked to confirm under "Needs Peter"; the orchestrator writes that entry.

## What to build
1. `src/earbrief/cluster.py`: `DEFAULT_THRESHOLD = 0.92`; replace the "guess" docstring (line 18)
   with one or two lines naming EAR-44, `eval/cluster_pairs/metrics.md` and that it also gates
   parent linking.
2. `tests/test_cluster.py:250`: expect 0.92. The parametrized explicit-threshold test (line 232)
   tests thresholds passed in, not the default; leave it unless it reads the default, and then
   keep what it proves. No test is weakened, skipped or deleted.
3. Run `recluster` once on the snapshot:
   `uv run python -m eval.cluster_threshold recluster --snapshot-url postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief_snapshot --from 2026-11-24 --to 2026-12-10 --old 0.82 --new 0.92`
   It writes `eval/cluster_pairs/recluster.md` (aggregates only). If it is too slow to finish in a
   foreground call under 10 minutes, stop and report BLOCKED with how far it got; do not
   background it or poll.
4. `eval/cluster_pairs/labelling.md`: the procedure (blind worksheet without similarity or bin, two
   independent agent labellers, no model API calls, orchestrator settles disagreements), the label
   rule from the spec, 198 pairs, 193 agreed (97.5%), 5 settled (4 different, 1 same), 135 same /
   63 different in the final labels. No item text.
5. Re-run `metrics` so `metrics.md` matches the final labels (it should be unchanged).
6. README: the `CLUSTER_THRESHOLD` row default `0.92`; in the EAR-44 subsection, the metrics table
   (t, n, false merges, P weighted, R weighted), the choice and why (the rule, close, 0.92), and the
   re-clustering aggregates from `recluster.md`, including what happens to multi-source stories.
   Say plainly that a higher threshold means more single-source stories, which the single-source
   credibility rule then holds out, and that pairs above 0.92 were not sampled. Fix the example
   `--new 0.86` to `--new 0.92` there and in the module docstring.
7. Script regression: run the narrowed suite including `tests/test_script_regression.py`. If the
   replay breaks because of the threshold, you may run `scripts/record-replies.sh --missing-only`
   **once**, record its cost in the report; if replay still fails, stop and report BLOCKED.

## Out of scope
DESIGN.md (Peter's), splitting the parent-link threshold, credibility rules, any other default.

## Done when
- [ ] `ClusterConfig.from_env().threshold == 0.92` with `CLUSTER_THRESHOLD` unset; the env override
  still works: `tests/test_cluster.py`.
- [ ] `recluster.md` exists with old/new stories, multi-source stories, mean count, and labelled
  `same`/`different` pairs co-clustered; the report states whether the move matches the labels
  (raising the threshold drops co-clustered `different` pairs proportionally more than `same`).
- [ ] `labelling.md`, `metrics.md` and README as above; no summaries, listener data or row dumps
  committed.
- [ ] `scripts/test.sh tests/test_cluster.py tests/test_cluster_threshold_eval.py tests/test_script_regression.py`
  passes; quote its last line.

## After merge (Peter)
Watch the first mornings' story counts at 0.92 (added to after-merge.md by the orchestrator).

## Paid calls
At most one `scripts/record-replies.sh --missing-only`, only if replay breaks (PLAN, Ninth run).

## Invariants
EI-1: a threshold change. Peter's plan rule authorises the choice; the commit flags it, and the
change is toward stricter merging.

## Changes
- Review round 1 (docs only): `README.md` ~763 must give the rule that fired (precision 0.930 at
  0.88, at or above 0.93), not "the 0.90 bin holds only 18 pairs" (the thin-bin rule is under 15
  and did not fire). `eval/cluster_pairs/README.md`: labels are now final; list `labelling.md`,
  `metrics.md` and `recluster.md` with one line each.
