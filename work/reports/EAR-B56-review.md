# EAR-B56 review report

Verdict: PASS
Summary: Every web, API and job message about when an episode comes now takes its words from one small pure module, read through
the worker's own `DeliveryConfig`. The words match the spec and the box's schedule. No due, date, tick, query or migration changed.
Two README lines are out of date; worth fixing before the commit.

Findings:
- [Should fix] README.md:1463: the `GET /me` row still lists `listener: {name, started, time_zone}`. Fix: add `delivery` to the
  shape, e.g. `{name, started, time_zone, delivery} or null`.
- [Should fix] README.md:1219-1221: says the public pages read only the sample's files, the sign-in switch, `PUBLIC_BASE_URL` and
  `FIRST_EPISODE_JOBS`. `/how-it-works` now also reads `DELIVERY_BY_TIME_ZONE` (the `app.py` docstring was updated, this was
  not). Fix: add "and `DELIVERY_BY_TIME_ZONE` (the run's start time in its diagram)".
- [Note] src/earbrief/web/templates/onboarding_subscribe.html:26: the Jinja comment "there is no morning to promise" is stale.
  Not visible to anyone.
- [Note] tests/durations.json:31: 4.1 s was measured before the tester added tests. Far below a shard's limit.
- [Note] tests/test_delivery_words.py (`test_only_delivery_words_writes_a_delivery_time`): `if count:` is always true, as every
  allowed count is at least 1.
- [Note] docs/screens/EAR-B56/: taken with first-episode jobs on, so the longer flag-off sentence in the yellow panel (jobs off)
  is tested but not pictured. Production has jobs on.

Checks run: read the full diff, the new module and tests, and three of the twelve screenshots (sign-up 375 light, Your mix 375
dark, how-it-works 1280 light). `scripts/test.sh tests/test_delivery_words.py tests/test_public_site.py`: 73 passed, last line
`== all checks passed`. The other files and iOS were not rerun; the tester's report covers them.

Invariants checked: EI-4 (no new query; the wording depends only on the flag and the listener's own job state), EI-5
(`/how-it-works` reads config only), EI-8 (no new logs), EI-10 (no migration or box change), EI-11 (unset, `0` and nonsense are
off; the run is untouched) all hold.

For the orchestrator:
- Specs still naming `jobs.MESSAGES`, now `jobs.message(state, by_time_zone)`: docs/specs/api.md:203, onboarding.md:150,
  today-page.md:72.
- docs/specs/api.md:107: the `/me` shape lacks `delivery`. docs/specs/first-episode-jobs.md:12: still says the subscribe page keeps
  the "first episode arrives tomorrow" line.
- With the flag on, the brief says every place reads "usually ready by 6am"; the spec's first-episode sentence is "usually by 6am".
  The code follows the spec, which wins.
