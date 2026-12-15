# 0019: How the app's listening events become learning signals

Date: 2026-12-05. Story: EAR-B29. Spec: `docs/specs/app-signals.md`. Builds on 0018 (what an event
means) and 0002 (follow_up_bonus from thumbs).

## Context

Since EAR-25 the profile update, the bandit and follow_up_bonus learn from thumbs only (DESIGN §9
"Signal strength"). EAR-B28a stores the app player's per-chapter `start`, `complete`, `skip` and
`stop` in `app_listen_events`. EAR-B29 asks that completes count as positive and skips as negative
alongside thumbs, at §9's original weights. Explicit thumbs win over implicit signals.

## Decision

- **One signal per (listener, story segment), from one place.** The module `signals.py` returns at
  most one value for each pair, either +1 or -1, with a timestamp and its source:
  - A thumb, when one exists. It wins over any event, at `segment_ratings.updated_at`.
  - Otherwise the latest `complete` or `skip` for that segment, by `occurred_at`:
    - `complete` gives +1;
    - `skip` gives -1.
  - `start` and `stop` on their own give nothing. "Started only" was a weak positive in the
    original §9. It is left out: a chapter that was paused and never finished says little, and
    "no signal is never a negative" stays true.
  - Only story chapters count. An event with a null `segment_id` (the open, the close) is ignored.
- **Original weights.** A complete weighs the same as a thumbs-up and a skip the same as a
  thumbs-down. They go through the same 60-day window, 21-day half-life and `DOWN_WEIGHT` 0.5.
  Topic weights become the smoothed positive-signal rate.
- **The seed fades by signals, not only ratings.** `SEED_FADE_SEGMENTS` counts segments that have
  any signal.
- **Bandit reward.** For an exploration segment, the signal is the reward: 1 for positive, 0 for
  negative. A thumb still wins.
- **follow_up_bonus** is earned when the parent story's segment has a positive signal: a latest
  thumb of up, or, with no thumb, a completion. A thumbs-down blocks it even if the segment was
  completed. Replay cutoffs (`rated_before`) filter events by `received_at`, the server's own
  clock, just as they filter ratings by `updated_at`.
- **No setting.** With no app events, every signal is a thumb and every output is identical to
  today's. That identity is tested (EI-11). The table fills only for listeners who use the app.
- **Metrics.** `/admin/metrics` gets a section showing completion and skip rate by story position
  over all app listeners. It is the only completion figure: G2 as originally written. Thumbs-based
  metrics are unchanged.

## Options considered

- *Implicit signals at a lower weight than thumbs.* The story asks for the original weights.
  Thumbs are still protected because they win per segment.
- *A setting to switch learning from events on.* It adds a box change and nothing safe: the
  outputs only change for listeners with events. Rejected.
- *Count `stop` without a later `complete` as a skip.* That would make a paused-and-abandoned
  chapter a negative, which is too strong. Rejected.

## Revisit when

There are weeks of app data: tune the weights, add adaptive `length_budget_s` from drop-off, and
decide on a weak positive for "started only". DESIGN §9's text describes thumbs only; updating it
is Peter's (see `work/BLOCKED.md`).

## Changes

- 2026-12-05 (EAR-B29b, from EAR-B29's review): "thumbs-based metrics are unchanged" has one
  exception. The "Seed versus learned" chart counts signals for the primary listener, because
  the seed it describes fades on signals. See `docs/specs/app-signals.md`, "Seed versus learned".
