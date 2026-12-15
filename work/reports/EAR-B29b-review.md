# EAR-B29b review report

Verdict: PASS
Summary: `_RATING_DAYS` now reads the shared `SIGNALS_CTE` for listener 1 with `:rated_before` NULL and
groups by the UTC date of `at`, so the seed curve counts exactly what `profile.rated_segments` counts and
no longer counts guests' thumbs. Caption and aria-label match the spec word for word. The change is small
and reuses the one signal definition, and the tests would fail on the old query.

Findings:
- [Note] src/earbrief/metrics.py:343: passes the literal `1` for `:listener`, not `listeners.PRIMARY`.
  This matches the rest of the module, whose queries all hard-code `listener_id = 1`. Fine as it is. A
  later cleanup could switch the whole module to the constant.
- [Note] src/earbrief/metrics.py:138-147: one segment counts once, on the day of its latest event. So
  listening to a segment again moves its count to a later day on the chart, though today's total does not
  change. This matches the spec ("UTC date of its `at`") and the existing "counts from its latest
  rating" rule (the tester raised it too).
- [Note] An app event's `occurred_at` comes from the client. If it is dated after `today`, the event
  is missing from today's `rated_to_date` but `profile.rated_segments` counts it. `listen_events.py:78`
  limits this to `FUTURE_SLACK`, so it can differ by at most a few events for under a day.
- [Note] Docs and spec: `docs/specs/app-signals.md` and decision 0019 "Changes" are the orchestrator's
  edits and agree with the code. `README.md` needs no change because it does not describe this chart.

Scope: everything under "What to build" is done. The "Rated" column, `_RATINGS_BY_DAY`, `rated_segments`
and the App listening section are untouched. There is no setting, migration or dependency. In the
existing seed-curve tests only additions and two `ruff format` reflows changed; no assertion was edited.
I found no unreported deviations.
Production fit: one aggregate query whose result has one row per day with signals. It runs inside the
database, so nothing is loaded per story and there is no N+1. Nothing to do after merge.
Web safety: the template change is static text only. Autoescaping is unchanged and no `|safe` was added.
Tests: the impl and tester tests cover complete/skip, start/stop, a thumb winning, repeated events,
the UTC date boundary, non-story chapters, a guest's thumb, a guest's event on a primary segment and a
guest's own episode. The old unfiltered query would fail several of them. The tester ran the full suite
as `--shard N/8` and every shard ended `== all checks passed`.

Invariants checked: EI-4 (thumbs filtered by `episodes.listener_id`; events by both `v.listener_id` and
the episode's listener), EI-11 (with no events and only primary thumbs, the existing tests are unchanged;
`rating IN (1,-1)` is a no-op under the CHECK constraint), EI-5, EI-8, EI-10, EI-3/EI-9 (not touched):
all hold
For the orchestrator: the impl report's status is BLOCKED (shard 3/5 timed out). The tester's 8-way full
run, allowed by the brief's Changes, replaces it. EAR-69b in PLAN.md tracks the shard budget. Shard 1/8
took 9m48s, so it is the one most likely to hit the cap next.
