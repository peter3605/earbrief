# 0023: Tune the clustering threshold from a blind, double-labelled, population-weighted sample

Date: 2026-12-09 · Story: EAR-44 · Status: decided by the orchestrator, within Peter's rule (PLAN.md,
"Ninth run")

## Context
`DEFAULT_THRESHOLD` (0.82) decides when two outlets' items become one story, and so how many
independent sources a story has (EI-1). Peter set the rule: the lowest threshold whose precision on
the sample is at least 0.95, the higher one when the sample is thin or the choice is close, labels
by the agents with no model calls, and only aggregates and public headlines committed. The
snapshot (22 Nov – 9 Dec) has 37 to 389 cross-outlet pairs (after excluding private items and alias-mapping origins) in each 0.02 bin from 0.70 to 0.92.

## Decision
- **Pairs are cross-origin items within 48 hours**, the only merges that change
  `independent_source_count`. Private (email-in) items are never sampled.
- **18 pairs per bin, 11 bins, 198 in all**, seeded, so every bin is represented and the bins near
  the decision have enough pairs.
- **Precision is weighted by each bin's population.** The equal-per-bin sample over-represents the
  rare high bins, where precision is highest; unweighted precision would overstate it and pick a
  lower (looser) threshold. Weighted is the conservative estimate.
- **Blind, double labelling.** Two agents label from a worksheet without similarity or bin, so the
  score cannot anchor them; the orchestrator settles disagreements. A follow-up with a new
  development is `different` (it is a parent story).
- **"Close" is mechanical:** precision at the pick under 0.97, or the next lower threshold at 0.93
  or more, or under 15 pairs in the pick's bin. Then the next higher threshold, and a Needs Peter
  entry.
- **The re-clustering check runs in memory** with a pure re-implementation of the greedy stage,
  proved equal to `cluster()` on the test database, and reads similarities from the snapshot with
  read-only SELECTs.
- **The same threshold links parent stories.** This task does not split it; the README says the
  change moves parent linking too.

## Why not the alternatives
- Unweighted precision: optimistic, for the reason above.
- One labeller: a single agent's reading of 198 pairs is unchecked; the agreement rate is itself
  evidence of how clear the labels are.
- Sampling item-to-story matches from a re-run: depends on the threshold being tuned.

## Revisit when
More listeners widen the topics (sports and niche topics may behave differently), or the embedding
model changes.
