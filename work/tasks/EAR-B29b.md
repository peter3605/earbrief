# EAR-B29b: Seed-versus-learned chart counts every signal, primary listener only

Story: https://www.notion.so/42e074d920fe812a8f1ddf50137eda38 (groomed by Peter 2026-12-06)
Depends on: EAR-B29 (eca7283, 838206c)

## Goal
Since B29 the profile's seed fades on every signal, a thumb or an app complete or skip. The
`/admin/metrics` "Seed versus learned" chart still counts only thumbs, and it counts every
listener's thumbs. After this task it shows the primary listener's real seed share.

## Context to read
- `docs/specs/app-signals.md`, section "Seed versus learned": **the contract**.
- `docs/decisions/0019-learning-from-app-events.md`, section "Changes".
- `src/earbrief/signals.py` (`SIGNALS_CTE`, its bound parameters), and how `profile.rated_segments`
  uses it.
- `src/earbrief/metrics.py` (`_RATING_DAYS` and where `rated_to_date` and `seed_weight` are built), and
  the metrics template's "Seed versus learned" section.
- `tests/test_metrics.py`: the existing seed-curve tests (around lines 290-320).
- `work/reports/EAR-B29-review.md`: the notes that led here.

## What to build
- `_RATING_DAYS` as the spec says: `SIGNALS_CTE` for listener 1, `:rated_before` NULL, counted per UTC
  date of `at`.
- The caption and aria-label wording from the spec.
- No new setting, migration or dependency.

## Out of scope
- The "Rated" column, `rated_segments`, any other metric, and the App listening section.
- DESIGN.md (§9 is Peter's).

## Done when
- [ ] App `complete` and `skip` events for listener 1 move `rated_to_date` and `seed_weight` on the day
      of their `occurred_at`. A thumb on the same segment counts once. `start` and `stop` count
      nothing. Each is covered by a test.
- [ ] A guest's thumbs and a guest's events do not move the primary's curve, covered by a test (EI-4).
- [ ] With no events and only primary thumbs, the existing seed-curve tests pass with their assertions
      unchanged. If any existing assertion would have to change (for example, a fixture gives a
      guest a thumb), stop and report it. Do not edit it.
- [ ] The caption and aria-label wording are checked by a page test.
- [ ] `scripts/test.sh tests/test_metrics.py tests/test_signals.py tests/test_profile.py` ends
      `== all checks passed`. That is a narrowed run: CI runs the full suite (Peter, 2026-12-05).

## After merge (Peter)
None.

## Paid calls
None.

## Invariants
- EI-4: the primary's chart reads only listener 1's signals.
- EI-11: no events means the same numbers as before, for primary-only data.

## Changes
- 2026-12-06, resumed from stash `09c8c3c` (Peter allowed the refused fix): wrap `src/earbrief/metrics.py`
  lines 254 and 342 with the Edit tool, then run the tests as a separate command. The full local
  run is now `scripts/test.sh --shard N/5` for N = 1..5 (CLAUDE.md rule 14), which replaces the
  narrowed run named above.
- 2026-12-06, after the resume: shard 3/5 hit the 600 s cap (shard 2/5 took 9m38s under load). The
  tester verifies with `scripts/test.sh --shard N/8` for N = 1..8 (tests/test_shards.py proves the
  8-way split runs every file once). EAR-69b makes the default larger.
