# 0020: "Sources and why" for each story segment

Date: 2026-12-05. Story: EAR-B30. Spec: `docs/specs/segment-why.md`. Builds on EAR-39's
`candidate_outcomes` (`docs/specs/candidate-log.md`).

## Context

EAR-B30 asks, for each segment:
- its outlets, with links;
- how many independent sources backed it;
- whether it was an exploration pick;
- the main reasons it scored well (topic match, importance, recency, corroboration) in plain
  words, with no raw scores.

The data must come from EAR-39's rows, and the view must exist in the app and on the web episode
page. `candidate_outcomes` keeps only the total score. The weighted terms are summed inline in
`rank.score` and thrown away.

## Decision

- **Record the terms where EAR-39 already writes.** For picked and exploration rows, the selection
  stores in `candidate_outcomes.detail`:
  - the weighted contribution of each ranking term;
  - the rules adjustment;
  - the independent-source count as this listener's ranking saw it.
  It is a jsonb key on an existing column, so there is no migration. Scores and the order of picks
  do not change; that is tested. Episodes made before this change have no terms; their view shows
  sources and the exploration flag and says the reasons were not recorded.
- **Plain words, no numbers but counts.** The reasons are the two largest positive weighted terms,
  each turned into one fixed sentence. A rule that raised the score adds "It matches
  something you asked for." (reworded in EAR-B47). An exploration pick says so first, in its own
  sentence. Raw scores and weights are never shown.
- **Outlets are the members this listener can see.** Private newsletter items belong only to their
  owner (EAR-50), so the list uses the same visibility as ranking (EI-4). Each outlet shows once,
  by publisher, linking to its article.
- **One service, two surfaces.** `why.py` builds the view. The JSON API adds it to each story
  segment of `GET /api/v1/episodes/{id}`; the fields are additive, so B27's decoder is unaffected.
  The web player (`/listen/{id}` and `/account`) shows it in a `<details>` per story chapter, with
  no JavaScript.
- **The iOS view is a separate part (B30b).** The app shows segments only in the player, B28b,
  which is blocked. Building a screen now would collide with the stashed player, so B30b waits on
  B28b.

## Options considered

- *New columns on `candidate_outcomes`.* A migration for a value only this view reads; jsonb is
  enough. Rejected.
- *Recompute the terms when the view is opened.* The profile, the weights and the recency have
  changed since. It would explain a choice that was never made. Rejected.

## Revisit when

Listeners ask for more detail, or the ranking gains a term: each term needs a sentence.

## Changes

- 2026-12-09 (EAR-B30b): in the app, "tapping a segment" opens the why sheet through a separate
  info button on the chapter row, because tapping the row already jumps to that chapter (B28b).
  Same words as the web block; the app adds no reasons of its own. Spec: `docs/specs/segment-why.md`,
  "B30b: iOS".
