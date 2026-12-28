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
A user whose listener is already **started** is redirected (303) to `/account` from step 1.
The podcast-app step (2) behaves as below. None of these routes takes a listener id or name from the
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
it. The ranking does not read it directly (decision 0010); later changes count through `topic_changes`
(decision 0035).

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
  - since EAR-B55, for a started listener other than the primary, records what was added and removed, so
    the next episode takes it into account (`docs/specs/topic-changes.md`). Never calls a model.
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

## Routes and pages (two steps since EAR-B44, decision 0031)

References: `docs/design/redesign/Topics.dc.html` and `AppPickApp.dc.html`, with their pictures in
`screens/`. Both pages extend `base.html`, use the tokens and components in `web-layout.md`, have one
`h1`, no `style=`, stay `noindex`, and show "Step N of 2" by the heading. Listeners never see "feed",
"RSS" or "rule" on them.

### Step 1: `GET` and `POST /onboarding/topics` (`onboarding_topics.html`)

One multipart-free form holding everything sign-up asks for. In reading order:

- `h1` "What do you want to hear about?", then "Pick at least one. You can change them any
  time in Your mix, and changes start with your next episode."
- **Topic cards**: a `fieldset`; each card is a `label` around a real checkbox (`name="topics"`,
  value = key), with the topic's name, its short text, and when checked its section colour and an ink
  tick. All by CSS, from `:checked`. Grid `minmax(210px, 1fr)`; one column is fine at 375. The checkbox
  keeps keyboard use and a visible focus ring on the card.
- **Region topics** in a second fieldset, "Local to Washington, DC" (`region_name`), never pre-checked.
- **"Anything more specific?"**: textarea `name="want"`, optional, placeholder "More about batteries.
  Less celebrity news.". One box: likes and dislikes both go in it.
- **Time zone**: the `_time_zone_select.html` control, compact, detected by script, Eastern without
  script. It is here, not on step 2, because the first episode's timing needs it before it is made.
- **"Your episode so far"** (`aside`, signal yellow, beside the form at 1280 and after the topics at
  375): `h2` "Your first episode", a summary, a stack with one coloured block per picked topic in
  catalog order, and the form's submit button "Make my episode".
  - The blocks are rendered by the server for every offered topic, `hidden`, and script shows the ones
    whose box is checked, on load and on change. The summary is a `role="status"` line: "Pick a topic
    to start building it." or "1 topic picked." / "3 topics picked.".
  - Without script the stack and count are absent and the button works.
  - Always shown, true words: "Your topics shape it. The day's news decides what makes it in." and,
    when `config.first_episode_jobs`, "It's usually ready within five minutes.", else the first-episode words
    in `docs/specs/delivery-words.md`. Never a length or a promise that each topic gets a story.
- **Pre-checked** as `onboarding.prechecked` says.

**POST, in this order.** Every refusal re-renders step 1 with the boxes, the text and the zone as
posted, and a `role="alert"` notice. Nothing is written by a refusal, except the rate limit's count.
1. Not signed in or no listener: 404. Started: 303 `/account`.
2. No offered topic among `topics`: 400, "Pick at least one topic."
3. Zone invalid: 400, "Pick a time zone from the list." A missing field means the default.
4. Rate limit, key and limits as before: 429, "Too many tries. Wait an hour and try again." No model call.
5. `save_topics`, then `onboarding.submit_about` (`dont_want=""`, `opml_data=None`), one transaction.
   A model failure never stops onboarding.
6. Render step 2 with the raw token, status 200, `Cache-Control: no-store`.

### `GET` and `POST /onboarding/about`
The old second step. Both answer as `/onboarding/topics` does for no session (404), and otherwise 303:
to `/account` when started, else to `/onboarding/topics`. The POST writes nothing. `onboarding_about.html`
is deleted. OPML import moves to Your mix (EAR-B46). `POST /api/v1/onboarding/about` is unchanged and
still takes `want`, `dont_want` and OPML.

### Step 2: choose a podcast app (`onboarding_subscribe.html`)
Rendered by `POST /onboarding/topics`, `POST /onboarding/feed-link` and `GET /onboarding/subscribe`.

- `h1` "Where do you want to listen?"
- **First-episode progress**: the `role="status"` line, its polling script and the no-script "Check
  again" link, as before (`docs/specs/first-episode-jobs.md`).
- **App rows**, full width, at least 66px high, whole row a link: Apple Podcasts, Overcast, Pocket
  Casts, with `onboarding.app_links`. A note under a name must be true; none is needed.
- **"Another app"**: "Other apps use a private link. Anyone who has it can hear your episodes, so don't
  share it.", the read-only field labelled "Your private link", and Copy (needs script, hidden without).
- **Done** goes to `/account`.
- **Time zone**: one line saying which zone is set, with a "Change" link to where it is changed now
  (`/account/mix`).
- **The link was already shown** (`GET /onboarding/subscribe`, started): no URL, the sentence that it
  was shown once, and the `POST /onboarding/feed-link` form, "Get a new link", with the hint that the
  old one keeps working for seven days. An unstarted user goes to step 1 (303).
- **Links switched off** (`config.serves_feed` false): the token is issued and the listener started; the
  page says "Podcast links are switched off right now; yours will appear on your account page." and
  shows no URL or app rows (EI-11).

`_app_rows.html` is shared with `/account/feed-link`, and `jobs.message` with the API and the iOS app:
both lose the word "feed" ("in your podcast app"). The states and JSON shape do not change.

### Card text and colour
`config/topics.yaml` gains two optional display fields: `about` (at most 60 characters) and `section` (a
display key from `config/sections.yaml`). The loader validates both. They are read from the file, not the
database: no column, no migration, and nothing about them in the API. `description` is untouched because it
seeds the profile. A topic without them, or a file that cannot be read, falls back to its description and
the neutral colour; the page never fails for it.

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
`POST /signin/confirm` → redirected to topics → pick two topics, one of them a region topic, with
text → podcast-app page with a URL. Then:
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
- a bad OPML file (through the API since EAR-B44);
- the rate limit;
- a started user sent to `/account` from step 1 and the old address;
- an unstarted user sent from `/account` to onboarding;
- the new-feed-link rotation (the old token stops working, the new one works);
- no session, and a user with no listener: 404;
- a second user's session never reads or changes the first user's listener (EI-4);
- a posted topic name or typed text containing `<script>` comes back escaped;
- the seed-text length with the whole real catalog chosen;
- `Cache-Control: no-store` on every page that shows a token;
- every new page passes the EAR-57 structure test, added to its page list.

## Since EAR-B26c

The about step's logic is `onboarding.submit_about`, shared with `POST /api/v1/onboarding/about`. Its order (time zone, rate limit, OPML, seed, interpret, time zone saved, `complete` under `FOR NO KEY UPDATE`, first-episode job when `FIRST_EPISODE_JOBS=1`) is in `docs/specs/api.md`, "Onboarding service and routes, B26c". It replaces the order given above.
