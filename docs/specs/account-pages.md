# Spec: account pages

For EAR-60 (account deletion is EAR-60b, `docs/specs/account-deletion.md`). Builds DESIGN §18.2 and
§18.11 on the accounts (`docs/specs/accounts.md`), onboarding (`docs/specs/onboarding.md`), the
layout (`docs/specs/web-layout.md`) and the first-episode jobs (`docs/specs/first-episode-jobs.md`).
Decision `docs/decisions/0012-account-pages.md` records the choices. The design wins where this file
differs.

## Who may see what

Every page and form below is for a **signed-in, started** user (session cookie, `CurrentUser`):
- Sign-in off (mail unset): 404, as `/account` today (`signin_guard`).
- No session: the same 404 notice as `/account` today.
- A user with no listener: `GET /account` keeps today's page ("Signed in as", sign out; no
  listener data, 200); every other account page and POST is 404.
- A user whose listener has not started: 303 to `/onboarding/topics`.
- A page only ever reads or changes the session user's own listener (EI-4). An id in a form that
  belongs to another listener (a preference id, an episode id) gets 404 and changes nothing.
- Renewed sessions re-set the cookie, as `/account` does today.

**Same-origin check on session POSTs.** Every POST that is authenticated by the session cookie (the
new account forms, and `/feedback` and `/listen` POSTs when they use the session, below) rejects a
request whose `Origin` header is present and is not the origin of `PUBLIC_BASE_URL`, with 403 and no
change. No `Origin` header: allowed (the cookie is `SameSite=Lax`). `PUBLIC_BASE_URL` unset: no
check. `Origin: null` (what browsers send for our own forms, because of `no-referrer`) is accepted only
with `Sec-Fetch-Site: same-origin`, compared exactly (decision 0032). One helper in `src/earbrief/web/app.py` (or `web/` beside it), used as a dependency. Token-
authenticated POSTs (`?t=`) are unchanged.

## The service module

`src/earbrief/account.py`. Routes call these and hold no SQL or business logic of their own
(§18.11: the iOS API will call the same functions). Each takes `listener_id` and touches only that
listener's rows.

- `latest_episode(conn, listener_id) -> EpisodeSummary | None`: the listener's most recent
  **published** episode (by `episode_date`, then id), with id, date and title. None if they have
  none.
- `rules(conn, listener_id) -> list[RuleGroup]`: the listener's stored submissions and their parsed
  rules with each rule's on/off state, newest first, as `/feedback` shows them today
  (`preferences.submissions`). Setup submissions are included and marked as "from sign-up".
- `add_rules(conn, listener_id, text, *, llm, now) -> AddResult`: the same path as typed text on
  `/feedback` today (`preferences.known_topics`, the rule parse, `preferences.store(...,
  listener_id=)`), factored out of the route so both call it. Empty text after strip: an error
  result, no model call. A failed parse stores the text with no rules, as today.
- `set_rule(conn, listener_id, preference_id, index, active) -> None`: `preferences.set_active`
  scoped to the listener; raises `NotFound` for another listener's preference or a bad index.
- `new_feed_link(conn, listener_id, *, now) -> str`: `feed_tokens.rotate(conn, None, now,
  listener_id=...)`, returning the raw token. The old token keeps working for `feed_tokens.GRACE`
  (7 days), as onboarding's new-link button.
- Topics reuse `onboarding.onboarding_topics`, `onboarding.saved_keys` and `onboarding.save_topics`
  unchanged (the ranking does not read `listener_topics` yet: decision 0010).

## Pages

All extend `base.html`, pass the EAR-57 structure test, and use the layout's classes (no inline CSS).
When the user is signed in and started, the header nav shows: **Episode** (`/account`), **Topics**,
**Rules**, **Feed link**, and the sign-out button.

### `GET /account`: today's episode
- Heading "Your episode".
- With a published episode: its date (as the feed shows it) and title, and **the `/listen` player
  with thumbs for that episode**, rendered from the same template partial and context as
  `GET /listen/{id}` (factor the player body into an include; `player.html` keeps working). The
  partial's forms and the rating script post to the session routes (no `t` in any URL on this page).
- With none: a `role="status"` notice with the first-episode state message from
  `jobs` (`docs/specs/first-episode-jobs.md`, the states table), so a new listener sees "queued",
  "being made now" or "arrives tomorrow morning".
- Below: "Signed in as {email}" and sign out, as today.

### `GET /account/topics`, `POST /account/topics`
- The same fieldsets as onboarding step 1 (main topics; region topics opt-in, never pre-checked
  unless saved), pre-checked from the listener's saved topics. Beta topics are left out, as in
  onboarding (Peter's rule).
- POST (field `topics`, repeated): `save_topics`; then 303 to `/account/topics?saved=1`, which shows
  a `role="status"` "Topics saved." No valid topic: 400, `role="alert"` "Pick at least one topic.",
  the boxes as posted, nothing saved.

### `GET /account/rules`, `POST /account/rules`, `POST /account/rules/toggle`
- Lists `rules(...)`: each rule's text with an on/off toggle (a small form per rule, a submit
  button whose label says what it will do: "Turn off" / "Turn on").
- A form to add rules in your own words: one `<textarea name="text">` with a `<label>` and a hint
  ("For example: less celebrity news, more about batteries."), one submit button.
- `POST /account/rules`: rate limit first, `accounts.allow(conn, "rules", keyed_hash(listen_salt,
  str(user_id)), limit=5, window=1 hour, now=now)`; over it: 429, `role="alert"` "Too many tries.
  Wait an hour and try again.", no model call. Then `add_rules`. Success: 303 to
  `/account/rules?added=1` (`role="status"` "Added."). Empty text: 400 with an alert, no model call.
  A failed parse: 303 with `?added=0` and a status line saying the text was kept but no rule was
  understood.
- `POST /account/rules/toggle` (fields `preference_id`, `index`, `active`): `set_rule`, then 303
  back to `/account/rules`. Another listener's preference: 404.

### `GET /account/feed`, `POST /account/feed-link`
- **Feed on** (`config.serves_feed`): a short explanation that the private link was shown at
  sign-up and cannot be shown again, and a form `POST /account/feed-link` with a `.button--danger`
  "Get a new feed link" and the hint that the old link keeps working for 7 days, so they can update
  their podcast app.
- `POST /account/feed-link`: `new_feed_link`, then render the subscribe content directly (status
  200, `Cache-Control: no-store`): the feed URL with its label and Copy button, and the three app
  links, from `_feed_link.html`.
- **Feed off:** no form and no URL; one line saying the feed is not available yet (EI-11).

## `/feedback` and `/listen` move to the session (DESIGN §18.2)

`GET /feedback`, `POST /feedback`, `POST /feedback/rules`, `POST /feedback/rate`, `GET
/listen/{id}` and `POST /listen/{id}/rate` resolve their listener like this:
1. **`t` present:** exactly as today (`feed_tokens.resolve`, grace period included). An invalid `t`
   is 404, **even with a valid session** (never fall back). Old show-notes links keep working.
2. **No `t`:** the session user's started listener. No session, no listener, an unstarted listener,
   or sign-in off: 404, as today for a missing token.
3. Either way, `_published_episode` still 404s an episode that is not that listener's (EI-4).

On a page reached by the session, every form action and the rating script's URL carry no `t`. On a
page reached by a token, they carry it as today. Show notes in the feed are unchanged in this task
(they keep `?t=`; when the token links end is a later decision, decision 0012).

## What stays as it is
- `/feed.xml`, `/audio`, `/chapters` and `/admin` accept only what they accept today; a session
  alone opens none of them.
- Onboarding, `/setup` and the morning run are unchanged.
- No migration.

## Text from users and feeds
Typed rule text, topic names and episode titles reach templates only through Jinja autoescaping. No
typed text, email, token or feed URL is logged (EI-8). The add-rules model call sends only the typed
text and the known topics, as `/feedback` does today.

## Tests (TestClient)
- Each page: 404 without a session, 404 with sign-in off, 303 to onboarding for an unstarted user.
- `/account` shows the latest published episode's player (and not another listener's newer one);
  with none, the first-episode state message.
- Topics: saved and pre-checked on return; none → 400 and nothing changed; beta topics absent.
- Rules: listed per listener only; add (with `OfflineLLMClient`) stores one submission for this
  listener; empty text → no model call; the rate limit (6th → 429, no model call); toggle flips
  `active`; toggling another listener's preference → 404 and unchanged.
- Feed link: rotate shows a working `/feed.xml?t=` URL with `no-store`; the old token works within
  the grace period; feed off → no form, and `POST /account/feed-link` changes nothing.
- `/feedback` and `/listen` by session: the page opens, rating works and is stored for that
  listener; forms carry no `t`; another listener's episode → 404; an invalid `t` with a valid
  session → 404; old `?t=` links still work unchanged.
- Same-origin: a session POST with a foreign `Origin` → 403 and no change; with no `Origin` → works.
- A session alone still gets 404 from `/feed.xml`, `/admin` and `/audio` (the existing test keeps
  these assertions; only `/feedback` and `/listen` leave its list, because the design moves them to
  the session).
- EI-8: no email, token or feed URL in the log for these routes (the access-log redaction covers
  `t`).
