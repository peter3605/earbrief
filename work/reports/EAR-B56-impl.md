# EAR-B56 implementation report

Status: DONE
Summary: New `delivery_words.py` is the source of every delivery time on web, API and job messages, following `DELIVERY_BY_TIME_ZONE` (unset is off: 5am New York time).
The time-zone select has a neutral label plus hint, and the iPhone empty list no longer promises a morning. No schedule logic changed.

Files changed:
- src/earbrief/delivery_words.py (new): the words for flag off and on
- src/earbrief/delivery.py: only the `RUN_STARTS_NEW_YORK` constant
- src/earbrief/jobs.py: `MESSAGES` is now `STATES` and `message(state, by_time_zone)`
- src/earbrief/web/{app,api}.py: WebConfig flag, page context, `delivery` on `/me`
- src/earbrief/web/templates/{_time_zone_select,how_it_works,onboarding_topics}.html: new words
- ios/Earbrief/Models/EpisodesModel.swift, ios/EarbriefTests/HomeTests.swift: empty-list sentence
- README.md: `DELIVERY_BY_TIME_ZONE`, `FIRST_EPISODE_JOBS`, delivery section
- docs/api/openapi.json: regenerated (see Deviations)
- tests/test_delivery_words.py (new, 45 tests), tests/durations.json, the tests below

Done when (tests are in tests/test_delivery_words.py unless named):
- Flag off and on, all listed places, three zones: the sign-up/subscribe, Today/Your mix, API and how-it-works tests
- Constant tie and date independence: the constant and 2027-03-20 tests
- No time written elsewhere, emails included: the search test (exact-text allow list) and its planted-string test
- One `DeliveryConfig` for web and worker; unset, `0`, nonsense off: the parametrized WebConfig test
- Select label, hint, no JavaScript: the select test and test_time_zones.py
- Schedule unchanged: `git diff` adds one constant in delivery.py; test_delivery_tick*.py pass
- Old sentences re-pinned, README: the runs below
- iOS: `scripts/ios-test.sh`, last line `== ios checks passed`

Tests: narrowed scripts/test.sh, 1 to 3 files per run, 913 passed, 0 failed across the final runs of each file; the last run (test_shards.py) ended `== all checks passed`. Full suite not run.
Migrations: none
Paid calls: none
Tests whose expected result changed (all for the new words, none weakened):
- test_account_pages, test_onboarding_probes, test_api (both `/me` assertions gain `delivery`), test_time_zones (label, aria, hint)
- test_public_site (how-it-works sentence; test_public_site_claims comment only)
- test_jobs (new sentences, one test renamed to `..._says_the_next_daily_run`), test_onboarding and test_api_onboarding (`jobs.message`, loops cover both flags)
- test_remaining_pages_probes: the jargon check reads `jobs.message` for every state and both flags (`MESSAGES` is gone)
Deviations from the brief:
- docs/api/openapi.json regenerated with `--write-schema`: the new `/me` field fails the schema test without it
- The search regex is broader than the brief, so the allow list also holds home's "outlets you can trust overnight" and metrics' "published by 06:00 New York time"
Questions for the orchestrator: none. For information: flag on, the first-episode sentence reads "usually by 6am" (the spec), not "usually ready by 6am" (the brief); "each morning" on home, share card and how-it-works is left as is.

Follow-up: applied the two README findings from the review and reworded the stale comment in onboarding_subscribe.html. `scripts/test.sh tests/test_delivery_words.py tests/test_public_site.py`: 73 passed, last line `== all checks passed`.
