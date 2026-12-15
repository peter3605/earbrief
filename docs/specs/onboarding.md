# Spec: onboarding

For EAR-58. Builds DESIGN §18.5 on the accounts (`docs/specs/accounts.md`), the waitlist and invites
(`docs/specs/waitlist.md`), the topic catalog (`docs/specs/topic-catalog.md`) and the layout
(`docs/specs/web-layout.md`). Decision `docs/decisions/0010-onboarding.md` records the choices. The
design wins where this file differs.

## Who gets onboarding

A signed-in user whose listener is **unstarted** (`users.listener_id` set, and that listener's
`started_at IS NULL`). Accepting an invite (`accounts.activate`, EAR-55) makes exactly such a user.
Onboarding ends by starting the listener, so it happens once.

Every route below needs sign-in to be on (`require_signin`) and a session (`CurrentUser`). Each
answer is a 404 (the existing `signin_notice.html` "Not found") for:
- no session, or an invalid one;
- a user with no listener.
A user whose listener is already **started** is redirected (303) to `/account` from steps 1 and 2.
The subscribe step (3) behaves as below. None of these routes takes a listener id or name from the
request: the listener is always the session user's own (EI-4).

## Redirects into onboarding

- `POST /signin/confirm`: after the session is set, 303 to `/onboarding/topics` when the user's
  listener is unstarted. Otherwise 303 to `/account`, as today.
- `GET /account`: an unstarted user gets 303 to `/onboarding/topics`.

## Storage

Migration `0025_listener_topics.py` (additive, EI-10):

```sql
CREATE TABLE listener_topics (
    listener_id bigint NOT NULL REFERENCES listeners(id),
    topic_key   text   NOT NULL REFERENCES topics(key),
    chosen_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (listener_id, topic_key)
);
```

The table records a listener's chosen topics. EAR-60's topics page and a later ranking story read
it. The ranking does not read it in this story (decision 0010).

## The service module

`src/earbrief/onboarding.py`. Routes stay thin, and the iOS API reuses these functions (§18.11).
Every function takes the listener id from the caller, which is the session user's.

- `onboarding_topics(conn) -> list[OfferedTopic]`: the topics a listener may choose:
  - enabled, not `beta` and not `local`, in catalog `position` order;
  - each with `key`, `name`, `description` and `region`.
  - **Beta topics are left out** (Peter, 2026-12-02: never offer a beta topic under a broader name
    than its sources cover; leaving them out is the allowed choice).
  - `local` topics (the DC traffic and weather segment) are not offered yet. Who gets the segment
    is decided by a `dc_traffic_weather` row in `listener_topics` (§18.12, EAR-68); offering it to
    other listeners is a follow-up waiting on Peter (work/BLOCKED.md).
- `save_topics(conn, listener_id, keys, *, now) -> list[str]`:
  - keeps only the keys that `onboarding_topics` offers, deduplicated, in position order;
  - raises `OnboardingError("no-topics")` if none remain;
  - replaces the listener's `listener_topics` rows in one transaction and returns the saved keys.
- `seed_text(topics: Sequence[OfferedTopic], want: str, dont_want: str) -> str`: the text that
  seeds the profile, built with `preferences.setup_text`.
  - The "want" part is one line per chosen topic, `- <name>: <description>`, followed by the typed
    `want` (if any) after a blank line.
  - `dont_want` is the typed text as is.
  - The result is always non-empty, because at least one topic is chosen. It is truncated to
    `preferences.MAX_SETUP_TEXT` by trimming the typed `want` first and then the typed `dont_want`.
    The topic lines are never trimmed. With 25 topics they fit well under 4,000 characters, and a
    test checks this against the real catalog.
- `finish(conn, listener_id, *, now) -> str`: starts the listener and returns the raw feed token,
  all in one transaction:
  - sets `listeners.started_at = now` where it is NULL;
  - issues the listener's feed token with `feed_tokens.rotate(conn, None, now, listener_id=...)`.
  - Called again for an already-started listener, it rotates again (this is the "new feed link"
    path below).

## Routes and pages

All pages extend `base.html` with the EAR-57 components: `.field`, `fieldset`/`legend`, `.notice`
with `role="status"` or `role="alert"`, and `.button--primary`. Every page has no `style=` and one
`h1`, and stays `noindex`. A small "Step N of 3" line sits under the heading.

### Step 1: `GET /onboarding/topics` and `POST /onboarding/topics` (`onboarding_topics.html`)
- **Main fieldset:** one checkbox per non-region topic (`name="topics"`, value = key), labelled
  with its name, with the description as a `.field__hint`.
- **Second fieldset**, "Local to Washington, DC" (from `region: dc`; the legend names the region
  with a small map from region code to place name, `dc` → "Washington, DC", unknown → the code):
  the region topics, **never pre-checked** (opt-in, §18.4).
- **Pre-checked:** the user's `requested_topics` from the waitlist that are offered and not region
  topics. On a return visit, the listener's saved `listener_topics` (region ones included, because
  the user chose them).
- **POST:** form field `topics` (repeated). Saves with `save_topics`, then 303 to
  `/onboarding/about`. No valid topic re-renders the page with status 400, a `role="alert"` notice
  ("Pick at least one topic."), and the boxes as they were posted.

### Step 2: `GET /onboarding/about` and `POST /onboarding/about` (`onboarding_about.html`)
- Reached with no saved topics: 303 to `/onboarding/topics`.
- **Form** (multipart):
  - `want` and `dont_want` textareas, both optional, with the same labels and hints `/setup` uses
    for listeners, in plain words;
  - an optional OPML file (`subscriptions`), with a one-line hint on how to export it from a
    podcast app;
  - one submit button ("Continue"), with a hint that every field may be left empty.
- **POST, in this order:**
  1. **Rate limit:** `accounts.allow(conn, "onboarding", keyed_hash(listen_salt, str(user_id)),
     limit=5, window=1 hour, now=now)`. Over the limit: status 429, the page re-rendered with
     "Too many tries. Wait an hour and try again." (`role="alert"`), and no model call.
  2. **OPML:** read and parsed as `/setup` does (`opml.parse`, capped read). On `OPMLError`: 400,
     the page re-rendered with the typed text kept and "That file isn't an OPML export."
     (`role="alert"`), and no model call.
  3. **Seed:** `text = seed_text(chosen topics, want, dont_want)`. Then interpret and apply it
     **through the same functions `/setup` uses** (`profile.interpret_setup` with the app's LLM
     client and `SETUP_TOKEN_CAP`, then `profile.apply_setup`), with `listener_id` = the user's
     listener and the OPML shows passed as `shows`.
     - The `/setup` failure rules apply unchanged: a failed parse stores the text with no rules,
       and a failed embed keeps the rules with no seed.
     - **A model failure never stops onboarding.** The user goes on to step 3, and the profile
       stays as seeded so far.
  4. **Finish:** `onboarding.finish`, then render step 3 directly (status 200, not a redirect,
     because the raw token cannot be read back later) with the response header
     `Cache-Control: no-store`.

### Step 3: the subscribe page (`onboarding_subscribe.html`)
Rendered by `POST /onboarding/about` and by `POST /onboarding/feed-link`. It holds:
- A notice (`role="status"`): "You're set up. Your first episode arrives tomorrow morning."
  EAR-59 changes this line when first episodes exist.
- **The feed URL**, `config.absolute("/feed.xml?t=" + token)`, shown in a read-only text input with
  a `<label>` "Your private feed link", and a **Copy** button. The button needs JavaScript
  (`navigator.clipboard.writeText`) in `{% block scripts %}`, says "Copied" in a `role="status"`
  span, and is hidden without JavaScript. The input still allows select-and-copy.
- **One line** saying the link is private: "This link is yours alone: anyone who has it can hear
  your episodes, so don't share it."
- **Three one-tap links**, built server-side from the feed URL (`u`, `https://...`), each a
  `.button`, with link text naming the app:
  - Apple Podcasts: `podcast://` + `u` without its `https://`.
  - Overcast: `overcast://x-callback-url/add?url=` + percent-encoded `u`.
  - Pocket Casts: `pktc://subscribe/` + `u` without its `https://`.

  These formats are unverified until a real device tries them (`after-merge.md`). Each link sits
  inside an escaped `href`, so the token is not reinterpreted.
- A link to `/account` ("Done").
- **If the feed is off** (`config.serves_feed` false, i.e. `FEED_TOKEN` or `PUBLIC_BASE_URL`
  unset): the token is still issued and the listener still started. The page shows "Feeds are
  switched off right now; your link will appear on your account page." (`role="status"`) and no
  URL or app links (EI-11). EAR-60 owns the account page's feed link.

### `GET /onboarding/subscribe` and `POST /onboarding/feed-link`
- `GET /onboarding/subscribe` for a started user shows the page **without** a URL. It says the link
  was shown once, and has a form `POST /onboarding/feed-link` with a `.button--danger` "Get a new
  feed link", and a hint that the old link stops working in podcast apps.
- `GET /onboarding/subscribe` for an unstarted user: 303 to `/onboarding/topics`.
- `POST /onboarding/feed-link` (started users only; unstarted: 303 to `/onboarding/topics`): calls
  `onboarding.finish`, which rotates the token, and renders step 3 with `Cache-Control: no-store`.
  The old token's expiry follows `feed_tokens.rotate`'s existing behaviour. The report must state
  what it is.

## What stays as it is

- `/setup` (admin, primary listener) is unchanged.
- The morning run is unchanged. A started listener is picked up by `all_listeners` from the next
  morning, as today.
- No mail is sent.
- Nothing here creates a `jobs` row: EAR-59.

## Text from users and feeds

Typed text, topic names and descriptions, and OPML titles reach templates only through
autoescaping. No typed text, email, token or feed URL is logged (EI-8). Model calls send only the
seed text and the show statements, as `/setup` does today.

## Tests (TestClient; Playwright is not a dependency: Peter, 2026-12-01)

The whole flow runs end to end with the `Site` fixture and a scripted `FakeLLMClient`: invite →
`POST /signin/confirm` → redirected to topics → pick two topics, one of them a region topic → about,
with text and an OPML file → subscribe page with a URL. Then:
- `GET /feed.xml?t=<that token>` returns 200;
- the listener is started, and `all_listeners` includes it;
- `listener_topics` holds the two topics;
- the setup rules and `bandit_arms` exist for that listener, and none of them for the primary or
  any other listener.

The edge cases each get a test:
- no topic;
- an unknown, beta, local or disabled key posted;
- a region topic never pre-checked, including when it was requested on the waitlist;
- the parse failing and the embed failing (onboarding still finishes);
- a bad OPML file;
- the rate limit;
- a started user sent to `/account` from steps 1 and 2;
- an unstarted user sent from `/account` to onboarding;
- the new-feed-link rotation (the old token stops working, the new one works);
- no session, and a user with no listener: 404;
- a second user's session never reads or changes the first user's listener (EI-4);
- a posted topic name or typed text containing `<script>` comes back escaped;
- the seed-text length with the whole real catalog chosen;
- `Cache-Control: no-store` on every page that shows a token;
- every new page passes the EAR-57 structure test, added to its page list.

## Since EAR-B26c

The about step's logic is `onboarding.submit_about`, shared with `POST /api/v1/onboarding/about`. Its order (time zone, rate limit, OPML, seed, interpret, time zone saved, `complete` under `FOR UPDATE`, first-episode job when `FIRST_EPISODE_JOBS=1`) is in `docs/specs/api.md`, "Onboarding service and routes, B26c". It replaces the order given above.
