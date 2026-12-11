# EAR-44a: Clustering-threshold eval tooling and the labelling sample (part of EAR-44)

Story: https://www.notion.so/429074d920fe819aa968fd8041117b0f
Depends on: none

## Goal
An eval module that draws a blind, binned sample of cross-outlet item pairs from the production
snapshot, and can later score labels and re-cluster in memory. After this task the sample and the
labelling worksheet exist; labelling and the threshold choice are EAR-44b.

## Context to read
- `work/PLAN.md`, "Ninth run": the snapshot rules and EAR-44's rules. They are binding.
- `docs/specs/cluster-threshold-eval.md`: the whole contract. Build everything in it **except**
  running `metrics` and `recluster` on real labels (there are none yet); implement and test those
  functions and commands now.
- `docs/decisions/0023-cluster-threshold-from-labels.md`: why weighted precision, blind labelling.
- `docs/decisions/0004-private-items.md`: private (email-in) items; never sampled.
- `src/earbrief/cluster.py`: `cluster()`, `canonical`, `independent_source_count`, `outlet_key`,
  publisher aliases, the SQL. The in-memory clustering must mirror it exactly; reuse its pure
  functions rather than copying them.
- `src/earbrief/script.py`: `window()`.
- `eval/replay.py`: the pattern for an eval CLI (`uv run python -m eval.<name>`), and its tests.
- `docs/conventions.md`: layout, style, tests.

## What to build
1. `eval/cluster_threshold.py` with the commands `sample`, `metrics`, `recluster` and the pure
   functions the spec names (`choose_threshold`, `cluster_in_memory`, the metric functions, the
   candidate-pair query, the URL guard). numpy is not installed and may not be added: use pgvector
   SELECTs for similarities and plain Python for the rest.
2. Run `sample` once against the snapshot:
   `uv run python -m eval.cluster_threshold sample --snapshot-url postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief_snapshot --from 2026-11-22 --to 2026-12-10 --per-bin 18 --seed 44`
   It writes `eval/cluster_pairs/pairs.csv`, `eval/cluster_pairs/population.json` and
   `var/eval/cluster_worksheet.md`. The candidate-pair query over the snapshot took about a minute
   in a hand check; that is fine, but do not run it in tests.
3. `tests/test_cluster_threshold_eval.py`: every item under "Tests" in the spec, on the test
   database (`conn` fixture) and pure inputs.
4. A short `eval/cluster_pairs/README.md`: what the files are, how they were made (the command
   above), and that summaries and any listener data are deliberately absent.

## Rules for the snapshot (from the plan; breaking one fails the task)
- Read-only, through the module only, with the URL given on the command line. Never set
  `DATABASE_URL` to it, never point `scripts/test.sh` or a test at it, never write to it.
- Never copy rows into the repo or your report beyond what the spec lets `pairs.csv` and
  `population.json` hold. Do not paste headlines or summaries into your report; give counts.
- Do not label pairs. Leave `label` empty.

## Out of scope
- Labelling, choosing the threshold, changing `DEFAULT_THRESHOLD`, the README's settings table, or
  `tests/test_cluster.py` (EAR-44b).
- Splitting the parent-link threshold from the merge threshold.
- Any change to `src/earbrief/` beyond a pure refactor that lets the eval reuse a function without
  copying it (say so in the report if you do one).

## Done when
- [ ] `sample` writes the three files; `pairs.csv` has 198 rows (or fewer only where a bin is
  short, said in the report), every bin `0.70`...`0.90` represented, no summary column, empty labels.
- [ ] No pair includes a private item, and no pair has two items of one origin (alias-mapped):
  covered by a test on the test database, and the report states the counts check on the real
  sample (e.g. a read-only query that both properties hold for all 198 pairs).
- [ ] The worksheet has every pair once, in shuffled order, without similarity or bin: covered by a
  test.
- [ ] A URL whose database name does not end `_snapshot` exits 2 without connecting: test.
- [ ] `cluster_in_memory` equals `cluster()` on a fixture (partition and counts): test.
- [ ] `choose_threshold` and the metrics: tests for each branch in the spec.
- [ ] `scripts/test.sh tests/test_cluster_threshold_eval.py tests/test_cluster.py` passes; quote its
  last line.

## After merge (Peter)
none

## Paid calls
none

## Invariants
- EI-1: credibility is code. This task changes no threshold; it builds the evidence.
- Privacy (decision 0004): private items never reach a committed file.
