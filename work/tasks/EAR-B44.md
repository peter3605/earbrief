# EAR-B44: Sign-up in two steps

Story: https://app.notion.com/p/440074d920fe8122995cd07c7a776f7b
Depends on: EAR-B41 (tokens and parts), EAR-B42 (section colours)

## Goal
A new listener picks topics, types anything more, presses "Make my episode", then picks a podcast app.

## Context to read
- `docs/specs/onboarding.md` ("Routes and pages" is rewritten for this story) and
  `docs/decisions/0031-two-step-sign-up.md`: the contract.
- `docs/design/redesign/Topics.dc.html`, `AppPickApp.dc.html` and their pictures in `screens/` (look at
  them): the reference for layout, colour, type and wording. Do not copy their code.
- `docs/specs/web-layout.md`: tokens and components. `docs/specs/first-episode-jobs.md`: progress.
  `docs/specs/api.md`, "Onboarding service and routes, B26c": what the API shares.
- `src/earbrief/{onboarding,topics,sections,jobs}.py`, `config/{topics,sections}.yaml`, the onboarding
  routes in `web/app.py`, `web/templates/{onboarding_topics,onboarding_about,onboarding_subscribe,
  _topic_fieldsets,_time_zone_select,_feed_link,_copy_script,account_feed}.html`,
  `web/static/earbrief.css`, `scripts/render-pages.py`.
- Tests: `test_onboarding.py`, `test_onboarding_probes.py`, `test_jobs*.py`, `test_topics.py`,
  `test_account_pages.py`, `test_time_zones*.py`, `test_api_onboarding*.py`, `test_web_layout*.py`.

## What to build
- Everything in the spec's "Routes and pages" section. `_topic_fieldsets.html` is shared with
  `/account/topics`: that page must keep working; it is rebuilt in EAR-B46.
- `config/topics.yaml` display fields, with these values (`about` / `section`):
  - world: "The biggest stories overnight, and why they matter." / world
  - us_politics: "National politics, and what the decisions change." / politics
  - business_markets: "Markets, earnings, the Fed and jobs." / business
  - tech: "The largest tech companies and what they make." / tech
  - ai: "Models and products that actually shipped." / tech
  - cloud_software: "For developers: tools, cloud and open source." / tech
  - science: "New findings, explained plainly." / science
  - health: "Drug approvals and public-health notices." / science
  - nfl: "Games, trades and injuries." / sports. nba: "Results, trades and injuries." / sports
  - mlb, nhl: "Results, trades, injuries and standings." / sports
  - soccer: "Results from the major leagues." / sports
  - dc_local: "Local government, transit and daily life." / local
  - dc_traffic_weather: "Today's traffic and weather." / local
- **Routes and access:** `/onboarding/*` is for the session user's own listener only. No request field
  names a listener. Same-origin and cookie checks, `no-store` and 404 rules stay exactly as they are.
- `onboarding.submit_about`, `save_topics`, `complete`, `finish` keep their signatures: the API uses them.
- `scripts/render-pages.py`: render step 1 (nothing picked, some picked, an error) and step 2 (link shown,
  episode being made; link already shown; links switched off). Remove the about page.
- **Tests that pin the old flow or wording** may change to pin the new (Peter approved). Tests of
  isolation, credentials, model failure, rate limit, escaping, contrast and structure keep their strength.
  Delete none: the bad-OPML web test moves to the API if the API has no equal one. List every changed
  assertion in the report, old and new.
- README and `docs/specs/first-episode-jobs.md` where they quote the changed messages or the three steps.

If the new code fails: a missing or bad display field gives plain cards, and a failed model call still
finishes sign-up. The morning run and the feed are not touched.

## Out of scope
- `/account`, `/account/topics`, `/account/rules` layouts; OPML on the web (EAR-B46); privacy, how it
  works, sign-in and waitlist pages (EAR-B47); iOS code; the API's shapes; any migration or dependency.

## Done when
- [ ] Step 1 matches the spec and the picture: cards, text box, zone, preview, "Make my episode".
- [ ] The preview fills and empties as boxes change, and starts right for pre-checked boxes. Say in the
      report how you exercised the script in headless Chrome.
- [ ] Without script: step 1 posts and gives step 2; no dead control and no empty preview on either page.
- [ ] One POST saves topics, seeds the profile, sets the zone, starts the listener, queues the first
      episode when that setting is on, and shows a link that `GET /feed.xml` accepts.
- [ ] Each refusal in the spec has a test for status, message, kept input, and that nothing was written.
- [ ] A second POST (double submit) stores no second setup row.
- [ ] `/onboarding/about` GET and POST redirect as specified, and the POST writes nothing.
- [ ] Step 2's three states, the progress line and its polling, `no-store` wherever a token shows.
- [ ] The API onboarding tests pass unchanged, except for message text.
- [ ] Every catalog topic has `about` and `section`; a bad value fails the loader; a missing one falls back.
- [ ] "feed", "RSS" and "rule" appear in neither page's visible text, nor in `jobs.MESSAGES`.
- [ ] Both pages are in the layout structure test's list. 44px targets, visible focus, no sideways scroll at
      375, dark mode, reduced motion.
- [ ] The narrowed suite passes: the files above plus `test_listener_report*.py`, `test_account_deletion.py`,
      `test_public_site_claims.py` and the remaining `test_api*.py`.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a
time. `FRESH_DB=1` in front clears rows left by a killed run. Add each new test file's measured time
to `tests/durations.json`, then run `tests/test_shards.py`. For looking at pages: render with
`scripts/render-pages.py` and use headless Chrome; stop any server you start.

## After merge
In `docs/checklists/after-merge.md` (the orchestrator adds them): sign up on a phone and add the podcast in
each of the three apps.

## Paid calls
None. Use the scripted `FakeLLMClient`.

## Invariants
- EI-4: only the session user's own listener. EI-8: no typed text, token or link in a log. EI-11: model
  failure or bad display data never stops sign-up.

## Changes
2026-12-25: the tech card's text held the word "rules", which the same brief bans. It is now "The largest
tech companies and what they make."; the word test must have no exception for it. The orchestrator
updated `docs/specs/first-episode-jobs.md`.
