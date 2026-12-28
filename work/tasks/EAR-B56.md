# EAR-B56: Say honestly when the episode arrives

Story: https://app.notion.com/p/444074d920fe81f49391eca3266ea593
Depends on: none

## Goal
No page, message or app screen promises 6am local, or "tomorrow morning", while everyone's episode is made at 5am New York time.

## Context to read
- `docs/specs/delivery-words.md` (the contract: exact words and places), `docs/decisions/0036-delivery-words.md`
- `src/earbrief/delivery.py`, `src/earbrief/jobs.py` (`MESSAGES`), `src/earbrief/web/app.py` (`WebConfig`, users of `MESSAGES`), `src/earbrief/web/api.py`
- `web/templates/_time_zone_select.html`, `onboarding_topics.html`, `onboarding_subscribe.html`, `account_episode.html`, `how_it_works.html`
- `ios/Earbrief/Models/EpisodesModel.swift` and `ios/EarbriefTests/HomeTests.swift`

## What to build
- `src/earbrief/delivery_words.py` and every use of it in the spec's "Where the words appear".
- The one Swift sentence and its test. Nothing else in `ios/`.
- README: `DELIVERY_BY_TIME_ZONE` is also read by web, for wording only; the `FIRST_EPISODE_JOBS` row's old sentence.
- `docs/` is the orchestrator's.

If the new code fails, the primary's episode is untouched: only web wording changes. An odd flag value means off.

## Out of scope
- Turning the flag on, `box/docker-compose.box.yml`, any schedule, timer, date or check.
- The home headline and share card, `/setup`, the sign-off. Converting times. Topic wording (EAR-B55) and import (EAR-B57).

## Done when
- [ ] Flag off: sign-up step 1 (jobs on and off, and re-rendered with an error), Your mix, the subscribe page (states none and
      later), Today with no episode, the polling route, and the API's first-episode and `/me` replies never say "6am",
      "tomorrow" or "in the morning", and where they give a time it is 5am New York time. Tested for listeners in Los Angeles,
      London and Tokyo.
- [ ] A test ties "5am New York time" to the constant, and shows the words do not depend on the date (one date with UK and US
      clocks out of step, such as 2027-03-20).
- [ ] Flag on: the same places say "usually ready by 6am in your time zone" and never "New York".
- [ ] A test fails if any template, or any web, jobs or mail module other than `delivery_words.py`, writes a delivery time or
      "tomorrow morning". List the allowed exceptions by exact text.
- [ ] `WebConfig` and the worker read the flag through the same `DeliveryConfig`; unset, `0` and nonsense are off.
- [ ] No outgoing email mentions a delivery time (check, and cover it in the search test).
- [ ] The select keeps its label, its keyboard use and an `aria-describedby` hint; pages work without JavaScript.
- [ ] The schedule code is unchanged: `git diff` touches no due, date or tick logic, and its tests pass.
- [ ] Tests pinning the old sentences pin the new ones and are no weaker. README updated; narrowed suite passes.
- [ ] iOS unit tests pass if the simulator is available (see README for the command); if not, say so in the report.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a time. `FRESH_DB=1` in front clears
rows left by a killed run. Cover the new tests plus onboarding (and probes), your mix, account pages, remaining pages, jobs, API
listener and onboarding, OpenAPI contract, delivery tick, and how-it-works tests. Add each new test file's measured
time to `tests/durations.json`, then run `tests/test_shards.py`.

## After merge (Peter)
Read sign-up and Your mix (the orchestrator adds it to `after-merge.md`).

## Paid calls
None.

## Invariants
EI-4 (the wording reads only the listener's own row, if any), EI-8 (no new logs), EI-11 (flag unset means off).
