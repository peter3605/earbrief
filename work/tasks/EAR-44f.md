# EAR-44f: Set the clustering threshold to 0.86 (Peter's decision; part of EAR-44)

Story: https://www.notion.so/429074d920fe819aa968fd8041117b0f
Depends on: EAR-44 (committed, 24fb932)

## Goal
`DEFAULT_THRESHOLD` becomes 0.86, the value Peter chose from the labelled sample, and every place
that says 0.92 is chosen (code, eval tool, eval README, top-level README, DESIGN.md) says 0.86 and
why. The eval tool stops "choosing" a threshold: it reports the 0.95 rule's pick as one line.

## Context to read
- `work/PLAN.md`, "Tenth run", EAR-44f bullet, and "Ninth run": the **snapshot rules** (read-only,
  only via `uv run python -m eval.cluster_threshold ... --snapshot-url`, never point `DATABASE_URL`,
  `scripts/test.sh` or a test at it, commit only aggregates). Binding.
- `work/BLOCKED.md`, "EAR-44: confirm the clustering threshold ...", the **Answer (2026-12-10)**:
  Peter's reasons, which the Decision section below restates.
- `docs/decisions/0024-cluster-threshold-086.md` (new) and `0023` (still stands except "close").
- `docs/specs/cluster-threshold-eval.md`, `metrics` section: the new `choose_threshold` contract.
- `eval/cluster_threshold.py`: `choose_threshold`, `Choice`, `render_metrics`, the module docstring,
  and the constants used only by the close step.
- `tests/test_cluster_threshold_eval.py` (~lines 365-425), `tests/test_cluster.py:250`.
- `src/earbrief/cluster.py` lines ~18 and 52.
- `README.md`: the `CLUSTER_THRESHOLD` settings row (~525) and "Clustering-threshold eval (EAR-44)"
  (~720-785).
- `eval/cluster_pairs/README.md`, `metrics.md`, `recluster.md`.
- `docs/DESIGN.md` §Stage 3 step 1 (~line 338) and §16 open question 2 (~line 698).

## What to build
1. `src/earbrief/cluster.py`: `DEFAULT_THRESHOLD = 0.86`; the docstring says 0.86 was chosen by
   Peter from the labelled sample (EAR-44, `eval/cluster_pairs/README.md`, decision 0024) and that
   it also gates parent linking.
2. `tests/test_cluster.py`: the default expectation becomes 0.86; the env-override check stays.
3. `eval/cluster_threshold.py`, per the spec: `choose_threshold(rows) -> float | None` returns the
   lowest `t` with weighted precision >= 0.95, or None. Remove the close-call step, the `Choice`
   type if nothing else needs it, and any constant used only by the close step. `render_metrics`
   ends with a "The 0.95 rule" section: `Lowest threshold with weighted precision >= 0.95: 0.90`
   (or `none`), then a line saying it is reported, not the choice, and that the threshold in use is
   `DEFAULT_THRESHOLD` (print the value imported from `earbrief.cluster`), Peter's decision, in
   `eval/cluster_pairs/README.md`, "Decision". No "Recommended threshold" anywhere. Docstring
   examples use `--new 0.86`.
4. Tests in `tests/test_cluster_threshold_eval.py`: remove the close-call tests and the
   "recommends 0.92" test (Peter directed this; it is not a weakening to log). Keep or adapt, so
   they still prove: the pick is the lowest qualifying `t`, not the best precision; 0.95 is
   inclusive; none reaches it → None; a `t` with no labelled pairs never qualifies; the lowest
   edge works. Add one test that `render_metrics` prints the pick line and the in-use threshold
   and contains no "Recommended".
5. Regenerate `eval/cluster_pairs/metrics.md` with `uv run python -m eval.cluster_threshold metrics`
   (tables must be unchanged; only the last section differs).
6. Run recluster once, in the foreground, against the snapshot:
   `uv run python -m eval.cluster_threshold recluster --snapshot-url postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief_snapshot --from 2026-11-24 --to 2026-12-10 --old 0.82 --new 0.86`
   It rewrote `recluster.md` in about 30 s last time. Expected multi-source stories 154 → 110 (the
   ninth run's in-memory figure); if it differs, report it, do not adjust anything. If it fails to
   reach the snapshot, stop and report BLOCKED.
7. `eval/cluster_pairs/README.md`: `recluster.md` is made with `--new 0.86`; add a **"Decision"**
   section: `DEFAULT_THRESHOLD` is 0.86, chosen by Peter on 2026-12-10, with his reasons (the step
   between 0.84 and 0.86 in the bins: 72-83% `same` below, 89-100% from 0.86 up; above 0.86 the
   differences are one or two labels in 18, which the sample cannot resolve; weighted precision
   0.845 → 0.936; 110 of 154 multi-source stories kept, 68 at 0.90); the 0.95 rule's pick was 0.90
   and the ninth run's close-call step had moved it to 0.92, the top edge of the sample, which is
   why it was dropped (decision 0024). Nothing may still say 0.92 is chosen.
8. `README.md`: settings row default `0.86`; the EAR-44 subsection: the `--new 0.86` example; the
   `metrics` bullet no longer mentions a recommendation or a close step (it reports the lowest
   threshold reaching 0.95); "Result" says `DEFAULT_THRESHOLD` is 0.86 (was 0.82), Peter's choice,
   with the reasons in short and a pointer to `eval/cluster_pairs/README.md`; keep the metrics
   table; the re-clustering table is 0.82 vs 0.86 from the new `recluster.md`, and the paragraph
   after it matches the new numbers (no "both drop to zero" claim unless true). Remove "Peter is
   asked to confirm". If episodes run short, `CLUSTER_THRESHOLD=0.82` restores the old behaviour.
9. `docs/DESIGN.md` (Peter allowed exactly these two edits): Stage 3 step 1 says threshold 0.86
   (tuned on a labelled sample of real pairs, EAR-44); §16 open question 2 starts
   `*Answered (2026-12-10):*` 0.86, from a blind-labelled sample of 198 production pairs in
   `eval/cluster_pairs/`, matching the style of questions 1 and 3. Change nothing else in DESIGN.md.
10. Run the narrowed suite: `scripts/test.sh tests/test_cluster.py tests/test_cluster_threshold_eval.py tests/test_script_regression.py tests/test_eligibility.py`
    (add other tests that read `DEFAULT_THRESHOLD`; `grep -rn DEFAULT_THRESHOLD tests src`). If
    the script-regression replay breaks because of the threshold, you may run
    `scripts/record-replies.sh --missing-only` **once**; record its cost in the report. If replay
    still fails after it, stop and report BLOCKED.

## Out of scope
The orchestrator's files (`docs/checklists/`, `docs/decisions/`, `docs/specs/`, `work/`).
Splitting the parent-link threshold, credibility rules, any other default, the sample or labels
(`pairs.csv`, `population.json`, `labelling.md` stay byte-identical), any other part of DESIGN.md.

## Done when
- [ ] `ClusterConfig.from_env().threshold == 0.86` with `CLUSTER_THRESHOLD` unset, and the env
  override still works: `tests/test_cluster.py`.
- [ ] `choose_threshold` returns the lowest `t` reaching 0.95 or None, with no close step, and
  `render_metrics` reports it as a line plus the in-use threshold, never "Recommended":
  `tests/test_cluster_threshold_eval.py`.
- [ ] `metrics.md` regenerated: tables unchanged, last section as above; `recluster.md` is 0.82 vs
  0.86 from the snapshot.
- [ ] `grep -rn "0\.92" src eval README.md docs/DESIGN.md` finds nothing that says 0.92 is the
  chosen or default threshold (bin edges and "not sampled above 0.92" are fine).
- [ ] `eval/cluster_pairs/README.md` has the Decision section; README and DESIGN.md updated as above.
- [ ] Narrowed `scripts/test.sh` run passes; quote its last line.

## After merge (Peter)
The orchestrator replaces the 0.92 watch item in `after-merge.md` with a 0.86 one.

## Paid calls
None expected. One `scripts/record-replies.sh --missing-only` only if replay breaks (step 10).

## Invariants
EI-1 (independent sources): a lower threshold than 0.92 merges more cross-outlet items, so
`independent_source_count` rises against 0.92 but stays below today's 0.82 merges; the labelled
precision at 0.86 is 0.936. No other invariant is touched.
