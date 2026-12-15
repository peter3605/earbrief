# Spec: tuning the clustering threshold on a labelled sample (EAR-44)

Decision: `docs/decisions/0023-cluster-threshold-from-labels.md`. Story: EAR-44. Plan: PLAN.md,
"Ninth run".

## The snapshot and its rules

`earbrief_snapshot` is a restore of production's database on the loop's Postgres (same server, user
and password as the test database, different name). The eval reads it **read-only** and is the only
code that does:

- Every command takes `--snapshot-url` and nothing else: no default, no fallback to `DATABASE_URL`
  or any other environment variable. The command refuses (exit 2) unless the URL's database name
  ends in `_snapshot`.
- Engines are created with `hide_parameters=True` and
  `connect_args={"options": "-c default_transaction_read_only=on"}`, and every transaction also
  runs `SET TRANSACTION READ ONLY`. Nothing is written to the snapshot, ever.
- Tests never touch the snapshot. They use the `conn` fixture on the test database.
- **What may be committed** (under `eval/cluster_pairs/`): item ids, headlines, outlet names,
  similarity, bin and label for the sampled pairs, plus aggregates. Never summaries, listener or
  user ids, emails, ratings, or anything about a listener. Summaries appear only in the labelling
  worksheet, under `var/eval/`, which is git-ignored.
- **Private items are never sampled:** an item whose `raw_items.listener_id` is not NULL or whose
  source has `kind = 'email'` cannot appear in a pair (decision 0004). The re-clustering includes
  them, as production does, because only aggregates leave it.

## Module: `eval/cluster_threshold.py`

Run as `uv run python -m eval.cluster_threshold <command> --snapshot-url URL ...`. Pure functions
hold the rules; the commands are thin I/O around them.

### Pairs and bins

- An item's **origin** is as in `earbrief.cluster.independent_source_count`:
  `outlet_key(cites_source or source)` mapped through `publisher_aliases`. A candidate pair is two
  items with different origins (so the pair would add an independent source if merged).
- Both items are `seen_at` (`COALESCE(published_at, fetched_at)`) in `[--from, --to)`, less than 48
  hours apart, and neither is private.
- Similarity is `1 - (a.embedding <=> b.embedding)`, computed by pgvector in a SELECT.
- **Bins:** 0.02 wide, `[0.70, 0.72)` ... `[0.90, 0.92)`, 11 bins, labelled by the lower edge
  (`"0.70"`). Pairs outside `[0.70, 0.92)` are not sampled.

### `sample`

`sample --snapshot-url URL --from 2026-11-22 --to 2026-12-10 --per-bin 18 --seed 44`

- Counts every candidate pair per bin (the **population**), then draws `--per-bin` pairs from each
  bin with `random.Random(seed)` over pairs sorted by `(item_a, item_b)`, `item_a < item_b`. If a bin
  has fewer candidates than `--per-bin`, it takes them all and says so.
- Writes, overwriting:
  - `eval/cluster_pairs/pairs.csv` (committed): `pair_id,item_a,item_b,outlet_a,outlet_b,headline_a,headline_b,similarity,bin,label`.
    `pair_id` is `p001`... in bin then item order; `similarity` to 4 decimals; `label` empty.
    `outlet_*` is the source's name. Headlines are `items.title`.
  - `eval/cluster_pairs/population.json` (committed): from, to, seed, per_bin, the snapshot's
    `alembic_version`, and `{bin: population}`.
  - `var/eval/cluster_worksheet.md` (not committed): one section per pair **in a seeded shuffled
    order**, with `pair_id`, and for each item its outlet, `seen_at` date, headline and summary.
    **No similarity and no bin**, so labelling is blind to them.

### Labels

Labels are `same` or `different`, written by people or agents, not code:

- `same`: both items report the same specific real-world event: the same incident, announcement,
  release, filing, game or decision, so that one outlet's item corroborates the other's. Different
  angles, quotes or levels of detail on that one event are still `same`.
- `different`: anything else, including the same topic or company on different events, a
  follow-up with a new development (that is a parent story, design §7 stage 3 step 5), a preview
  versus a result, and two unrelated items that share words.

Two labellers work from the worksheet independently into `var/eval/labels-A.csv` and
`labels-B.csv` (`pair_id,label`). The orchestrator settles every disagreement by reading the pair
and writes the final label into `pairs.csv`'s `label` column. `eval/cluster_pairs/labelling.md`
(committed) records the procedure, the rule above, the agreement rate and the number of
disagreements settled; no item text.

### `metrics`

`metrics` (no database): reads `pairs.csv` and `population.json` and fails if any label is empty or
not `same`/`different`. For each candidate threshold `t` in 0.70, 0.72, ... 0.90:

- `n(t)`: sampled pairs with `similarity >= t`; `false_merges(t)`: of those, labelled `different`.
- **Weighted precision** `P(t)`: each bin's `same` rate weighted by its population, over bins at or
  above `t`: `sum_b N_b * same_b / n_b` divided by `sum_b N_b`, for bins with lower edge `>= t`.
  This estimates precision over all candidate pairs, not the equal-per-bin sample (which
  over-represents the rare high bins). Unweighted precision is shown alongside.
- **Weighted recall** `R(t)`: weighted `same` pairs at or above `t` divided by weighted `same` pairs
  in `[0.70, 0.92)`.
- Pairs above 0.92 are not sampled; they are assumed to merge under every candidate, so `P(t)` is a
  lower bound on precision over all pairs at or above `t`. The report says so.

Writes `eval/cluster_pairs/metrics.md`: one table row per `t` (t, n, false merges, P weighted,
P unweighted, R weighted) and the per-bin table (bin, population, sampled, same, different), and
prints the same.

`choose_threshold(rows) -> float | None` (pure): the lowest `t` with `P(t) >= 0.95`, or None if no
`t` reaches it (a `t` with no labelled pairs never qualifies). It is reported, not applied
(decision 0024): `metrics.md` ends with a "The 0.95 rule" section saying
`Lowest threshold with weighted precision >= 0.95: 0.90` (or `none`) and that the threshold in use
is `earbrief.cluster.DEFAULT_THRESHOLD` (printed), Peter's decision, recorded in
`eval/cluster_pairs/README.md`, "Decision". There is no close-call step and no "recommended"
threshold. (Changed 2026-12-10, decision 0024; before that a close call moved the pick up one bin.)

### `recluster`

`recluster --snapshot-url URL --from 2026-11-24 --to 2026-12-10 --old 0.82 --new <t>`

Re-runs clustering **in memory** for each episode date in `[--from, --to)`, at each threshold, and
reports aggregates. It never writes to the snapshot.

- `cluster_in_memory(days, items, similarity, threshold)` (pure) mirrors `earbrief.cluster.cluster`
  run once per day in order: each day's window is `earbrief.script.window(date)`; that day's
  unclustered items, oldest first by `(seen_at, id)`, join the best story whose `last_seen_at` is in
  the window if its similarity (to the story's canonical item) is `>= threshold`, else start a
  story; canonical is `earbrief.cluster.canonical`; counts use
  `earbrief.cluster.independent_source_count` with the snapshot's publisher aliases. Items already
  clustered on an earlier day stay put. Parent linking is not simulated.
- Item-to-item similarities come from pgvector SELECTs over each window's items (read-only), held
  in a dict keyed by `(min_id, max_id)`.
- Writes `eval/cluster_pairs/recluster.md`: for old and new: stories, stories with
  `independent_source_count >= 2`, mean count; and over the labelled pairs both of whose items are
  in the simulated range: `same` pairs that end in one story, `different` pairs that end in one
  story. The check the story asks for: moving from old to new changes co-clustered `same` pairs and
  co-clustered `different` pairs in the direction and roughly the ratio the labels predict (lowering
  the threshold joins more `same` pairs than `different` ones; raising it the reverse), and the
  number of multi-source stories moves with them.

### Tests (`tests/test_cluster_threshold_eval.py`)

- The URL guard: a database name not ending `_snapshot` exits 2; no engine is created.
- Candidate pairs on the test database: different origins only (a credit and a feed of one
  publisher count once), the 48-hour limit, private items excluded, bins edges correct.
- Sampling is deterministic for a seed and takes all of a short bin.
- The worksheet has no similarity or bin; `pairs.csv` has no summary column.
- Metrics: weighted versus unweighted precision on a hand-built sample, recall, and `choose_threshold`
  (the lowest, not the best; 0.95 inclusive; none; an empty bin never qualifies).
- `cluster_in_memory` gives the same partition and counts as `earbrief.cluster.cluster` on the test
  database for a two-day fixture with joins, a cross-day join and a publisher alias.
