# EAR-B46: Build Your mix

Story: https://app.notion.com/p/440074d920fe810ab4cccfa7254486c4
Depends on: EAR-B44, EAR-B45

## Goal
One page, `/account/mix`, holds a listener's topics, own words, podcast import and time zone.

## Context to read
- `docs/specs/your-mix.md`: the contract. `docs/design/redesign/screens/AppMix.png` (look at it) and
  `AppMix.dc.html`: the reference. Do not copy its code.
- `docs/specs/account-pages.md`, `web-layout.md`, `today-page.md`, `docs/decisions/0010` and `0012`.
- `src/earbrief/{onboarding,preferences,profile,opml,account}.py`; `web/app.py` (the `/account/*` routes, `/setup`
  for the capped upload read); templates `account_topics`, `account_rules`, `_topic_fieldsets`,
  `_time_zone_select`, `_account_nav`, `onboarding_topics`; `scripts/render-pages.py`.
- Tests that read `/account/topics` or `/account/rules`: `grep -rl "account/topics\|account/rules" tests`.

## What to build
- Everything in `docs/specs/your-mix.md`. Delete the two old templates once nothing uses them, and point every
  link at `/account/mix`.
- **Who may see what:** the page and every POST act only on the session user's own listener. No session: as the
  other account pages. A wrong origin on any POST, the new one included: refused before the body is
  used and before any model call (a missing `Origin` header is allowed, decision 0012). Another listener's `preference_id`: 404.
- `scripts/render-pages.py`: the page with several topics and words (one off, one unparsed, one from sign-up),
  empty, with an error, and after an import.
- Tests that pin the old two pages may change to pin the new one. Tests of isolation, credentials, limits,
  escaping and structure keep their strength; delete none. List every changed assertion in the report.
- CSS follows decision 0033: rules only this page uses go in one area file linked from `{% block styles %}`;
  the CSS a page links stays under 32 KB.
- Add `/account/mix/shows` to the list of session POSTs in `tests/test_same_origin.py`.
- Look before you report: start the rendered pages or read `docs/screens/EAR-B45/` for how Today came out, and
  keep the same column width, panel padding (40px at 1280) and group gaps (16 to 28px). Two rounds of B45
  went on cramped spacing.
- README where it names the old pages.

If the new code fails: the morning run and the podcast do not touch it. A failed import leaves the profile as it was.

## Out of scope
- Making the ranking read topics; changing `Rule.describe()`, `/feedback`, `/setup`, the API or iOS; any
  migration or dependency.

## Done when
- [ ] The page matches the spec, one column at 375, 44px targets, visible focus, dark mode, no sideways scroll.
- [ ] Every form works without JavaScript, including the switches.
- [ ] Both old GET addresses redirect; with no session they behave as the other account pages do.
- [ ] Every POST has a test for no session, wrong origin and another listener's data.
- [ ] `import_shows`: tests for success, repeated import (no model call), bad file, too large, no shows, no client,
      model error, the cap, the limit; each failure leaves `profile`, `preferences` and `bandit_arms` unchanged, and
      success leaves `preferences`, `bandit_arms` and the learned vector unchanged. Another listener's profile is
      untouched.
- [ ] `Rule.plain()` is tested for every action and scope; no number, "score" or "rule" in the page's visible text.
- [ ] No ISO date, "feed" or "RSS" in the page's visible text; dates use the listener's zone.
- [ ] Typed words, notes and entities holding `<script>` or quotes are inert, `aria-label`s included.
- [ ] No typed text or show title in a log (EI-8).
- [ ] The narrowed suite passes: the files above and every test that failed on the way.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a time.
`FRESH_DB=1` in front clears rows left by a killed run. Add each new test file's measured time to
`tests/durations.json`, then run `tests/test_shards.py`. Stop any server you start.

## After merge
In `docs/checklists/after-merge.md` (the orchestrator adds them): import a real export from a phone.

## Paid calls
None: tests use a stub client.

## Invariants
- EI-4, EI-8, EI-11.

## Changes
- 2026-12-26: "missing origin" removed: decision 0012 allows it, and the shared guard stays as it is. Four
  look items in `work/reports/EAR-B46-look.md`; the spec is updated to match. Not a fix round.
