# EAR-60: Add the account pages: today's episode, topics, rules, feed link

Story: https://www.notion.so/429074d920fe81038ac7e0358cba4120
Depends on: EAR-54, EAR-57, EAR-58, EAR-59 (all done)

The story also asks for account deletion. That is split into EAR-60b (decision 0012) and is **out
of scope here**.

## Goal
A signed-in listener gets account pages: today's episode in the player with thumbs, their topics,
their rules (add in their own words, switch on or off), and a new feed link. `/feedback` and
`/listen` work from the session as well as from the old token links.

## Context to read
- `docs/specs/account-pages.md`: **the contract**. Build exactly this, and report any part you
  cannot.
- `docs/decisions/0012-account-pages.md`: why the feed link is replaced rather than shown, why a
  present `t` always decides, and why there is an `Origin` check.
- `docs/DESIGN.md` §18.2 (the session vs. token paragraph) and §18.11 (logic in service modules).
- `docs/specs/onboarding.md` (step 1 topics, step 3 subscribe partial, the 404 rules),
  `docs/specs/web-layout.md` (header nav, structure test), `docs/specs/first-episode-jobs.md` (the
  states table) and `docs/specs/accounts.md`.
- `src/earbrief/web/app.py`:
  - `current_user`, `_set_session_cookie`, `signin_guard`, `GET /account`;
  - `feedback_guard`, `require_feedback_token`, `WebConfig.feedback_listener`, `get_listener`;
  - the `/feedback` and `/listen` routes, `feedback_context`, `player_context`, `rate`,
    `_published_episode`, `_feedback_redirect`, `_listen_path`;
  - `subscribe_page` and `POST /onboarding/feed-link`.
- `src/earbrief/preferences.py` (`submissions`, `store`, `set_active`, `known_topics`),
  `src/earbrief/onboarding.py`, `src/earbrief/feed_tokens.py`, `src/earbrief/jobs.py` (the state
  message), `src/earbrief/accounts.py` (`allow`).
- Templates: `account.html`, `feedback.html`, `player.html`, `onboarding_topics.html`,
  `onboarding_subscribe.html`, `base.html`.
- Tests that use these routes: `tests/test_accounts.py` (incl.
  `test_a_session_cookie_alone_opens_none_of_the_token_routes`), `tests/test_multi_listener.py`,
  `tests/test_player.py`, `tests/test_preferences.py`, `tests/test_web.py`,
  `tests/test_media_urls.py`, `tests/test_token_rotation.py`, `tests/test_onboarding.py`, and the
  layout structure test.
- `README.md`: the web app / pages section, which this task updates.

## What to build
Everything in `docs/specs/account-pages.md`:
- `src/earbrief/account.py` with the functions listed there; routes call it and hold no SQL.
- The pages `GET /account` (rewritten), `/account/topics`, `/account/rules` (+ add and toggle),
  `/account/feed` and `POST /account/feed-link`, with their templates, and the signed-in header nav.
- The player body as a partial used by both `player.html` and `/account`; the subscribe content as a
  partial used by onboarding step 3 and `POST /account/feed-link` (no visible change to onboarding).
- `/feedback` and `/listen` accepting the session when there is no `t`, with forms and the rating
  script carrying `t` only on token-reached pages.
- The same-origin dependency on session-authenticated POSTs.
- Tests, and the README section.

**Who may see what:** every account page is signed-in and started only; no session or sign-in off
→ 404; unstarted → 303 to onboarding. A wrong id → 404. A session never opens `/feed.xml`,
`/admin`, `/audio` or `/chapters`.

**One existing test changes on purpose:** `test_a_session_cookie_alone_opens_none_of_the_token_routes`
drops `/feedback` and `/listen` from its list, because DESIGN §18.2 moves them to the session. Keep
every other assertion in it, and add tests proving that a session opens only its own listener's
`/feedback` and `/listen`. Name the change under "Tests whose expected result changed" in your
report. Any other existing test whose expected result changes must be listed there with the reason;
do not delete or loosen any other test.

**The morning run is not touched.**

## Out of scope
- Account deletion (EAR-60b). The account page gets no delete button yet.
- Ending the `?t=` links, or changing the show notes in the feed.
- Using `listener_topics` in ranking. Re-seeding the profile when topics change.
- `/setup`, `/admin` and onboarding behaviour (only the shared partials move).
- A migration, a new dependency, HTMX.

## Done when
- [ ] **Access:** every new page and POST gives 404 without a session and with sign-in off, and 303
  to `/onboarding/topics` for an unstarted user. Checked by tests.
- [ ] **Today's episode:** `/account` shows the player with thumbs for the listener's latest
  published episode (never another listener's), and with none, the first-episode state message.
  Thumbs given there are stored for that listener. Checked by tests.
- [ ] **Topics:** saved, shown pre-checked on return, none → 400 and nothing saved, beta topics
  absent. Checked by tests.
- [ ] **Rules:** listed for this listener only; adding stores one submission (OfflineLLMClient);
  empty → no model call; a 6th add in an hour → 429 and no model call; toggling flips `active`;
  another listener's preference → 404 and unchanged. Checked by tests.
- [ ] **Feed link:** a new link is shown once with `no-store` and works in `/feed.xml`; the old one
  works within the grace period; feed off → no form, and the POST changes nothing. Checked by tests.
- [ ] **Session `/feedback` and `/listen`:** open and rate by session; forms carry no `t`; another
  listener's episode → 404; an invalid `t` with a valid session → 404; old `?t=` links unchanged.
  Checked by tests.
- [ ] **Same-origin:** a session POST with a foreign `Origin` → 403, nothing changed; no `Origin` →
  works. Checked by tests.
- [ ] **EI-8:** no email, token or feed URL logged by these routes. Checked by a test.
- [ ] Every new page passes the EAR-57 structure test.
- [ ] README updated: the account pages and the session/token rule for `/feedback` and `/listen`.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`: sign in on a phone and use each account page (play and
rate today's episode, change topics, add and switch off a rule, get a new feed link and update the
podcast app with it).

## Paid calls
none. Adding rules uses the existing rule-parse prompt unchanged; tests use `OfflineLLMClient`.

## Invariants
- **EI-4:** every page and form reads and changes only the session user's listener; a present `t`
  decides the listener exactly as today.
- **EI-5:** public pages are unchanged and read no listener data.
- **EI-8:** no token, email or feed URL in logs; the new feed URL appears only in the no-store
  response body.
- **EI-11:** feed off → no feed-link form; sign-in off → the pages 404, as `/account` does today.

## Changes

- After review round 1 (2026-12-03, PASS with two should-fix items; see
  `work/reports/EAR-60-review.md`), fix round 1 does exactly these:
  1. `src/earbrief/web/app.py`: one helper reads the session cookie (`_session_user(request, conn,
     now)` or similar), used by both `current_user` and `require_feedback_listener`; fix the
     `current_user` and `get_listener` docstrings to match.
  2. Move the region-grouping loop shared by `topics_page` and `topics_form` into one function in
     `src/earbrief/onboarding.py` (e.g. `topic_groups(conn)`), called by both.
  3. `src/earbrief/account.py` `_run`: do not catch a `RuntimeError` raised by the model call
     itself, so an error can never run the call twice. Only the "no running event loop" case falls
     back. A test proves the call runs once when it raises.
  4. Put the doc comment at `app.py` ~197 back above `PRIVATE_HEADERS`.
  No behaviour change beyond item 3, and no test's expected result changes.
- Spec clarified before review (no code change): a user with no listener keeps today's `/account`
  page; every other account page is 404 for them.
