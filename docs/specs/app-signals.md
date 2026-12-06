# Spec: learning signals from thumbs and the app's listening events (EAR-B29)

Decision: `docs/decisions/0019-learning-from-app-events.md`. Reads `app_listen_events`
(`docs/specs/listen-events.md`, B28a).

## Module `src/earbrief/signals.py`

- The SQL that yields one signal per (listener, story segment), as a CTE fragment or a function
  returning SQL. Three callers reuse it: `profile._RATINGS` and `arm_counts`, and the `follow_up`
  column in `script.py`. Each caller uses the same text, not a copy.
- Its columns: `segment_id`, `value` (+1 or -1), `at` (timestamptz) and `source` (`'thumb'` or
  `'app'`).
- Inputs:
  - the listener;
  - an optional cutoff, `rated_before`: ratings by `updated_at < cutoff`, events by
    `received_at < cutoff`. None means no cutoff.
- Rules:
  1. A thumb, from `segment_ratings` with `rating` of 1 or -1, on a story segment of one of this
     listener's episodes. The value is the rating and `at` is `updated_at`.
  2. Otherwise, the latest `complete` or `skip` from `app_listen_events` for this listener and
     segment, ordered by `occurred_at` then `id`:
     - `complete` gives +1;
     - `skip` gives -1;
     - `at` is the event's `occurred_at`.
  3. `start` and `stop` give nothing; neither do events with a null `segment_id`, nor events on a
     non-story segment.
  4. Everything is filtered by the listener (EI-4): another listener's events or thumbs never
     reach this listener's signals.
- Python helpers, if useful, live here too: for example a `Signal` dataclass and a pure function
  that merges thumbs and events. Unit-test any pure function directly.

## Profile update (`profile.update`)

- `_RATINGS` reads signals instead of ratings alone. `recent`, `decay`, `learned_vector`,
  `learned_topic_weights`, `blend` and `rated_segments` keep their maths: a +1 is "up", a -1 is
  "down".
- `UpdateResult.rated` now counts segments with a signal. Add `from_app: int`, the number of those
  whose source is `'app'`. The one log line, if there is one, gains that count; it never carries
  event contents.
- The seed fade counts every segment with a signal.

## Bandit (`profile.arm_counts`, `_UPDATE_ARM`, graduation)

- An exploration segment's reward is its signal: +1 gives alpha + 1, -1 gives beta + 1, and no
  signal adds no trial. Priors and `GRADUATION_TRIALS` are unchanged. `bandit.py` stays read-only.

## follow_up_bonus (`script.py`, `_CANDIDATE_COLUMNS`)

- `follow_up` is true when the signal on the parent story's segment, in this listener's episodes
  before `:date`, is +1. When the parent has segments in several episodes, take the latest signal
  by `at`, then `segment_id`, as today.
- `rated_before` applies through the signals cutoff, so a replay sees only what the server had
  received then.
- `rank.py` and `config/ranking.yaml` do not change.

## `/admin/metrics`

- A new section, "App listening (last 30 days)", from a query in `metrics.py` over **every**
  listener's events. The other sections stay primary-listener only. Admin-only, like the rest of
  the page.
- Table rows are story positions: 1, 2, ... for the n-th story segment in its episode, numbered as
  `_BY_POSITION` does. Columns:
  - `started`: the (listener, segment) pairs with at least one `start` whose `occurred_at` falls in
    the window;
  - `completed`: those pairs whose latest `complete`/`skip` is `complete`;
  - `skipped`: those pairs whose latest `complete`/`skip` is `skip`;
  - `completion rate` and `skip rate`: `completed` and `skipped` over `started`, as percentages.
    Pairs with neither are counted in `started` only.
- An "All positions" total row. When the window has no events, one sentence says no app listening
  has been reported yet, with no table or chart.
- Thumbs do not change these rates: this is what the player saw.
- Accessible like the other admin tables: a caption, `th scope`, and numbers right-aligned as the
  page already does.

### Seed versus learned (EAR-B29b, from EAR-B29's review)

The profile's seed fades on every signal (`profile.rated_segments`), so the chart that shows the
seed's share counts the same thing:
- `_RATING_DAYS` reads `signals` (`SIGNALS_CTE`) for listener 1 with `:rated_before` NULL, and
  counts one per signal on the UTC date of its `at` (a thumb's `updated_at`, an event's
  `occurred_at`). This also adds the listener filter the old query lacked: a guest's thumbs no
  longer move the primary's curve.
- The caption says "by the signals so far (story thumbs, and the app's completes and skips)", and
  "It fades out over N signals". The chart's aria-label says "by signals".
- The "Rated" column of the daily table, and every other thumbs metric, stay as they are.
- With no events and no guest thumbs, the numbers are the same as before.

## Unchanged behaviour (EI-11)

With `app_listen_events` empty, the profile embedding, topic weights, arms, graduations,
follow-up flags and every existing metric are identical to today's. The existing tests in
`test_profile.py`, `test_bandit.py`, `test_follow_up.py` and `test_metrics.py` pass with their
assertions unchanged. A new test adds events for a second listener only and shows that the first
listener's update results, arms and follow-up flags are the same as with no events at all.

## Tests (B29)

- Signals:
  - a thumb beats a complete and a skip on the same segment, in both directions;
  - the latest of `complete` and `skip` wins;
  - `start` or `stop` alone gives nothing;
  - non-story chapters are ignored;
  - another listener's events are never used;
  - the cutoff filters on `received_at`.
- Profile:
  - a completed-only segment moves the embedding and topic weight like a thumbs-up;
  - a skipped-only one moves them like a thumbs-down;
  - thumbs and events mix in one update;
  - `from_app` is counted;
  - the seed fade counts app signals.
- Bandit:
  - a completed exploration segment adds alpha;
  - a skipped one adds beta;
  - a thumbs-down beats a completion;
  - a normal-slot segment changes nothing.
- follow_up:
  - a completed parent with no thumb earns it;
  - a thumbs-down parent that was completed does not;
  - a skipped parent does not;
  - a replay cutoff before `received_at` ignores the event;
  - another listener's completion does not count.
- Metrics:
  - rates by position on a fixture with two listeners;
  - the latest event wins;
  - start-only pairs count in `started`;
  - the empty state;
  - the route renders the section behind the admin token.
