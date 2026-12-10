# EAR-B29 review report

Verdict: PASS
Summary: `signals.py` is the single definition of a segment's signal (thumb wins, else latest
complete/skip by `occurred_at`, `id`), and every reader prepends the same text: `_RATINGS`,
`rated_segments`, `arm_counts` (via `ratings()`) and `script._CANDIDATE_COLUMNS`. The maths is
untouched, the listener filter is on both the event row and the episode, the cutoff uses
`received_at`, and the metrics section matches the spec. Tests are thorough and could fail.
One stale docstring to fix; nothing blocks.

Findings:
- [Should fix] src/earbrief/profile.py:1, 18-21 (also the arm bullet at 31-35): the module docstring
  still says the profile is "learned from thumbs" and that the nightly update learns "not from
  completes and skips". That is now false for app listeners, and this docstring is where the next
  person learns why the update works as it does. Fix: line 1 -> "...then learned from thumbs and
  the app's listening signals (section 9)". Replace lines 18-21 with: the nightly update learns from
  one signal per story segment (:mod:`earbrief.signals`): a thumb on the feedback page
  (`segment_ratings`), else the app player's latest `complete` (up) or `skip` (down) (EAR-B29,
  decision 0019). Podcast-app listening ranges are still not used, because those apps download the
  whole episode up front (EAR-25). Section 9's update with signals in place of completes and skips.
  In the arm bullet, say "every signal on an exploration segment" instead of "every thumb", and
  "a signal on a topic's normal slot" instead of "a thumb on". Doc only, no test change.
- [Note] src/earbrief/metrics.py:138-144 and metrics.html:141-145 (tester's second item): the
  "Seed versus learned" chart and the daily table's Seed column count thumbs only, while
  `profile.rated_segments` now fades the seed on all signals. For an app listener the page will
  overstate how much of the profile is the seed. This is not a defect in this change: decision 0019
  says "Thumbs-based metrics are unchanged", and the spec's EI-11 section pins existing metrics.
  But the chart's stated purpose ("how much of the profile is still the setup seed") no longer holds
  once app events exist. See "For the orchestrator".
- [Note] src/earbrief/metrics.py:138 (`_RATING_DAYS`, existing code): it has no listener condition,
  so guests' thumbs already feed the primary's seed curve. This predates B29. Worth fixing in the
  same follow-up.
- [Note] src/earbrief/script.py:531-555: `signals` is referenced once, inside the correlated
  `follow_up` subquery, so Postgres will inline it and may recompute `signal_events` for each
  candidate with a parent story. The cost is bounded by one listener's events (indexed by
  `listener_id`) and the query runs only in the morning batch, not on a page, so no action is
  needed now. If `script` stage timings grow, use `signals AS MATERIALIZED`.
- [Note] src/earbrief/metrics.py:160-165: `numbered` numbers every story segment ever. It is cheap
  at today's size; restrict it to episodes with events in the window if the page slows down.
- [Note] `segment_ratings.rating` is CHECK (-1, 1) (migration 0008), so the new `rating IN (1, -1)`
  filter and the thumbs-only `follow_up` ordering are identical to before. EI-11 holds by
  construction as well as by test.

Invariants checked: EI-1, EI-2 (no threshold or credibility rule touched), EI-3/EI-9 (no
provider calls), EI-4 (`v.listener_id` and `e.listener_id` both bound to `:listener`; the
cross-listener aggregate is admin-only, as the spec says; tested both ways), EI-5 (no public page
touched), EI-8 (the log line gains a count only; tested), EI-10 (no migration), EI-11 (no
setting; no events gives thumbs-only output; existing tests unchanged, verified additions-only).
All hold.
For the orchestrator: decision 0019 and the spec keep "Seed versus learned" on thumbs, but the
seed now fades on signals, so the chart will misreport the seed share for app listeners. Suggest
a small follow-up story: drive `_RATING_DAYS` from `signals` for listener 1 (the date of `at`), add
the missing listener filter, and reword the chart caption to "signals (thumbs and app
completes/skips)". This would change an existing metric's assertion only when events exist, so
the brief should say that explicitly. DESIGN §9 text remains Peter's (already in BLOCKED.md).
