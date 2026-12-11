# 0024: The clustering threshold is 0.86, Peter's call on the labelled sample

Date: 2026-12-10 · Story: EAR-44 · Status: decided by Peter (`work/BLOCKED.md`, EAR-44 entry, answered
2026-12-10). Supersedes 0023's "close" rule; the rest of 0023 stands.

## Context
Decision 0023's close-call step moved the 0.95 rule's pick (0.90) one bin up, to 0.92: the top
edge of the sample, where no labelled `same` pair merges (recall 0 within 0.70-0.92). Re-clustering
the snapshot at 0.92 kept 47 of 154 multi-source stories.

## Decision
- **`DEFAULT_THRESHOLD = 0.86`.** The bins show the real step between 0.84 and 0.86: 72-83% `same`
  below it, 89-100% from 0.86 up. Above 0.86 the differences are one or two labels in 18, which the
  sample cannot resolve. Weighted precision goes from 0.845 (0.82) to 0.936, and 110 of 154
  multi-source stories remain (68 at 0.90).
- **The eval no longer chooses.** `choose_threshold` returns the lowest threshold with weighted
  precision of at least 0.95 (or none), and `metrics.md` reports it as one line, not as the choice.
  The close-call step is removed with its tests. The threshold in use is recorded in
  `eval/cluster_pairs/README.md`, "Decision".
- If the first mornings at 0.86 run short, `CLUSTER_THRESHOLD=0.82` in `box/docker-compose.box.yml`
  restores today's behaviour without a code change.

## Revisit when
As in 0023: more listeners and topics, or a new embedding model.
