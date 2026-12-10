# Clustering-threshold sample (EAR-44)

Evidence for choosing `DEFAULT_THRESHOLD` (decision 0023, spec `docs/specs/cluster-threshold-eval.md`).

- `pairs.csv`: 198 cross-outlet item pairs, 18 from each 0.02 similarity bin between 0.70 and 0.92.
  Columns: pair id, item ids, outlet names, headlines, similarity, bin, label. Labels are final
  (135 same, 63 different); the procedure is in `labelling.md`.
- `population.json`: how many candidate pairs each bin held, the date range, seed and the
  snapshot's schema revision. Metrics weight each bin by these.
- `labelling.md`: how the pairs were labelled.
- `metrics.md`: precision and recall per threshold, made by `uv run python -m eval.cluster_threshold metrics`.
- `recluster.md`: aggregates only from re-clustering the snapshot's episode days in memory, made by
  the `recluster` command with `--old 0.82 --new 0.92`.

Made with, against a restore of production's database, read-only:

```sh
uv run python -m eval.cluster_threshold sample --snapshot-url postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief_snapshot --from 2026-11-22 --to 2026-12-10 --per-bin 18 --seed 44
```

Item summaries, listener ids and anything about a listener are deliberately absent, as are private
(email-in) items. The labelling worksheet, which does carry summaries, is written to
`var/eval/` and is git-ignored.
