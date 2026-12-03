# EAR-58: Build onboarding: pick topics, refine in your own words, subscribe

Story: https://www.notion.so/429074d920fe81b58164d666836dd1d0
Depends on: EAR-51, EAR-54, EAR-55, EAR-57 (all done)

## Goal
An invited user who signs in for the first time does three things: picks topics from the catalog,
optionally says in their own words what they want (with an optional OPML file), and gets their
private feed link with one-tap buttons for podcast apps. Their profile and exploration priors are
seeded for their own listener, and the listener starts, so the morning run builds their episodes
from then on.

## Context to read
- `docs/specs/onboarding.md`: **the contract**. Build exactly this, and report any part you cannot.
- `docs/decisions/0010-onboarding.md`: three pages, why the ranking does not read
  `listener_topics` yet, beta topics left out, the feed link shown once, no CSRF token.
- `docs/DESIGN.md` §18.2, §18.4, §18.5 and §18.12.
- `docs/specs/accounts.md`, `docs/specs/waitlist.md`, `docs/specs/topic-catalog.md` and
  `docs/specs/web-layout.md`.
- `src/earbrief/web/app.py`:
  - `current_user`, `require_signin` and `_set_session_cookie`;
  - `/signin/confirm` and `/account`;
  - `/setup` (`setup_context`, `submit_setup` and its OPML read), the pattern to reuse for a
    listener;
  - `/waitlist` (topic checkboxes);
  - `config.absolute` and `serves_feed`.
- `src/earbrief/accounts.py` (`activate`, `allow`, `offered_topics`), `src/earbrief/topics.py`,
  `src/earbrief/feed_tokens.py` (`rotate`), `src/earbrief/profile.py` (`interpret_setup`,
  `apply_setup`), `src/earbrief/preferences.py` (`setup_text`, `MAX_SETUP_TEXT`),
  `src/earbrief/opml.py` and `src/earbrief/listeners.py` (`all_listeners`).
- `src/earbrief/admin.py` `add_listener`: the precedent for creating and seeding a listener.
- `tests/test_accounts.py` (`Site`, `make_config`, `user`) and `tests/test_waitlist.py`
  (`seed_topics`, `invite_one`, the invite → active test). `tests/test_cold_start.py` (`SetupLLM`)
  shows how to script the parse and embed calls. `tests/test_web_layout.py` holds the page list for
  the structure test.
- `README.md`: the accounts and waitlist sections, and "Pages and the stylesheet".

## What to build
Everything in `docs/specs/onboarding.md`:
- migration `0025_listener_topics.py`;
- `src/earbrief/onboarding.py`;
- the redirects from `/signin/confirm` and `/account`;
- the routes `/onboarding/topics`, `/onboarding/about`, `/onboarding/subscribe` and
  `/onboarding/feed-link`, with their three templates;
- the tests;
- the README.

Two small additions:
- **Carried from EAR-57's axe run:** every `.table-wrap` in every template gets `tabindex="0"`,
  `role="region"` and an `aria-label` naming its table, so a keyboard can scroll it. Extend the
  structure test to require all three on each `.table-wrap`.
- `scripts/render-pages.py` also renders the three onboarding pages: topics, about, and subscribe
  with a fake token.

**Who may see what:** every onboarding route needs a session. No session, or a user with no
listener, gets 404. A started listener's user is redirected (303) to `/account` from steps 1 and 2.
The listener is always the session user's own; no route reads a listener id or name from the
request.

## Out of scope
- First-episode jobs, and progress on the subscribe page (EAR-59).
- Account pages for changing topics, rules or the feed link later (EAR-60). `/account` changes only
  by the redirect.
- Making the ranking read `listener_topics` (decision 0010).
- Changing `/setup`, the morning run, `preferences.parse`, the prompts or any model call. The paths
  are reused as they are.
- Playwright, HTMX or any new dependency. Mail.
- Changing which topics the waitlist offers.

## Done when
- [ ] **End-to-end with TestClient and a scripted LLM:** invite → `POST /signin/confirm` →
  redirected to `/onboarding/topics` → pick two topics, one a region topic → about, with text and
  an OPML file → subscribe page with the feed URL. Then:
  - `GET /feed.xml?t=<token>` returns 200;
  - the listener is started and appears in `all_listeners`;
  - `listener_topics` holds exactly the two keys;
  - setup rules and `bandit_arms` rows exist for that listener only.
  Checked by a test.
- [ ] **Seed text:** it opens with one line per chosen topic (`- name: description`), then the
  typed text. It is never empty, and with every offered topic of the real `config/topics.yaml`
  chosen it fits `MAX_SETUP_TEXT` with the typed text trimmed first. The model sees only that text
  and the OPML show statements. Checked by unit tests and by asserting the scripted client's
  recorded calls.
- [ ] **Topics offered:** beta, `local` and disabled topics are never shown, and are refused when
  posted. Region topics sit in their own fieldset and are never pre-checked, not even when
  requested on the waitlist. Non-region requested topics are pre-checked. Posting no valid topic
  gives 400 with an alert. Checked by tests.
- [ ] **Failures never block:** a failed parse, or a failed embed, still ends on the subscribe page
  with a started listener (the `/setup` rules for what is stored). A bad OPML gives 400 with the
  typed text kept, and makes no model call. Over 5 submits an hour gives 429 and no model call.
  Checked by tests.
- [ ] **Redirects:**
  - an unstarted user goes from `POST /signin/confirm` and from `GET /account` to onboarding;
  - a started user goes from both onboarding steps to `/account`;
  - `/signin/confirm` for a started user still goes to `/account`;
  - `GET /onboarding/about` with no saved topics goes to topics.
  Checked by tests.
- [ ] **Feed link:**
  - the subscribe page shows `PUBLIC_BASE_URL/feed.xml?t=<token>`, the copy button, the one-line
    privacy note and the three app links in the spec's formats;
  - every response that shows a token has `Cache-Control: no-store`;
  - `GET /onboarding/subscribe` for a started user shows no URL;
  - `POST /onboarding/feed-link` issues a new token that works, and the report states what happens
    to the old one (rotate's grace);
  - with the feed off, the listener still starts and the page shows no URL.
  Checked by tests.
- [ ] **Access (EI-4):**
  - no session, an expired session, or a user with no listener gets 404 on every onboarding route;
  - user B's session never reads or writes user A's listener, topics, rules, arms or token;
  - the primary listener's profile, rules and arms are unchanged by another user's onboarding.
  Checked by tests.
- [ ] **Escaping:** `<script>` in typed text that is re-rendered, and in an OPML title, comes back
  escaped. Checked by a test.
- [ ] **Layout:** the three new pages pass the EAR-57 structure test (added to its page list), and
  every `.table-wrap` has `tabindex="0"`, `role="region"` and an `aria-label`. Checked by the
  structure test.
- [ ] Migration 0025 upgrades and downgrades on a database that already has rows. Checked by the
  migration tests.
- [ ] `scripts/render-pages.py` renders the three onboarding pages. Run it once and list the files
  in the report.
- [ ] README updated: an "Onboarding" note in the accounts part of the web service section (the
  flow, the routes, beta and local topics left out, the feed link shown once, the rate limit), with
  the test command that covers it.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`:
- On a real phone, invite a test address and walk the whole flow (Peter's answer on EAR-46: a phone
  walkthrough instead of Playwright).
- Tap each of the three app buttons on a device that has that app (Apple Podcasts, Overcast,
  Pocket Casts) and confirm that each opens a subscribe prompt for the private feed. Change the
  link formats if one fails.
- Confirm that the new listener's first episode arrives the next morning.

## Paid calls
none. Onboarding calls the same parse and embed functions as `/setup`, which tests fake; the
prompts do not change.

## Invariants
- **EI-4:** every onboarding read and write is keyed by the session user's own listener. A second
  user can never touch the first user's listener.
- **EI-5:** no public page changes.
- **EI-8:** no typed text, email, token or feed URL is logged. Pages that show the token are
  `no-store` and `no-referrer`.
- **EI-10:** migration 0025 only adds a table.
- **EI-11:** no new setting. With mail off, sign-in is off and so is onboarding (`require_signin`).
  With the feed off, onboarding still finishes. The primary listener and `/setup` behave as today.

## Changes

- After review round 1 (2026-12-03, PASS with one should-fix), fix round 1 does only this (see
  `work/reports/EAR-58-review.md`): move the two pieces of onboarding logic out of the routes into
  `src/earbrief/onboarding.py`, so the iOS API can reuse them:
  1. `onboarding.complete(conn, listener_id, text_raw, result, *, now) -> str`: the `/setup`
     store-or-apply rule for a parse or embed result (failure included), then `finish`; returns the
     raw token. `POST /onboarding/about` calls it.
  2. `onboarding.prechecked(conn, user_id, listener_id) -> set[str]`: the boxes that start checked
     (saved `listener_topics` if any, else waitlist-requested non-region offered topics).
     `GET /onboarding/topics` calls it.
  Each gets unit tests. Behaviour and existing tests do not change.
- Carried to later stories, not this one: a double-tapped "Continue" can make two model calls
  (EAR-59's lock); onboarding's model calls are outside the daily spend cap (EAR-59 calls
  `guards.global_cap_reached`); `listener_topics` must be deleted before its listener, and the
  account page should link the new-feed-link form, hidden when the feed is off (EAR-60).
