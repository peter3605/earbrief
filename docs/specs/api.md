# Spec: the JSON API (`/api/v1`) and Sign in with Apple

Decision: `docs/decisions/0016-api-and-apple-sign-in.md`. Design: DESIGN §18.11. Builds on
`docs/specs/accounts.md`, `account-pages.md`, `account-deletion.md`, `onboarding.md`,
`media-urls.md`. Built in three parts: B26a (auth, me, deletion, schema), B26b (topics, rules,
episodes, ratings, feed link), B26c (onboarding).

## Common rules

- Router: `src/earbrief/web/api.py` (`APIRouter(prefix="/api/v1")`), included by `create_app`.
  Handlers are thin: parse with pydantic models, call a service function, return a pydantic model.
  No SQL in `api.py`.
- Every route depends on the web's `signin_guard`: sign-in off means 404 for the whole API.
- **Auth:** dependency `api_user` reads `Authorization: Bearer <token>`, calls
  `accounts.resolve_session(conn, token, kind="api", now=...)`. Missing, malformed, over-long,
  expired, ended, a `web` session token, or a user not `active` → **401
  `{"error": "unauthenticated"}` with the header `WWW-Authenticate: Bearer`** (EI-4 as amended by
  Peter on 2026-12-06, `/api/v1` only; EAR-B26d). Cookies are never read under `/api/v1`.
  - Every route that needs a bearer can answer this 401; the tables below do not repeat it. A
    "404" in the tables means not found, not owned or no listener, never a bad bearer.
  - The code `unauthenticated` is used for nothing else. The app signs out on it and only on it:
    the 401 `invalid_token` and `invalid_link` codes of the sign-in and Apple-link routes mean the
    *submitted* token failed, not the session.
  - A valid bearer asking for another listener's data, or a user with no listener, still gets 404
    `{"error": "not_found"}`. Sign-in off (`signin_guard`) still makes the whole API 404, before
    any bearer check.
- `resolve_session` gains a keyword `kind: str | None = None`; the web cookie path passes
  `kind="web"`. With `kind` given, a session of the other kind resolves to None.
- **Errors** are JSON `{"error": "<code>"}` with the status in the tables below. A validation error
  is 422 (FastAPI's default body is fine). Something the listener does not own is 404
  `{"error": "not_found"}` (EI-4), the same as something that does not exist.
- Rate limits reuse `accounts.allow` and the web's keys and limits where a web twin exists; over
  the limit → 429 `{"error": "rate_limited"}`.
- Nothing returned contains a token hash, another listener's data, or a raw feed token, except
  the one response that creates it (session, feed link).
- **Schema:** `create_app` sets `openapi_url=None, docs_url=None, redoc_url=None` on the app, and
  `api.py` serves `GET /api/v1/openapi.json` built with `fastapi.openapi.utils.get_openapi` from the
  API router's routes only (title "earbrief API", version "1"). No auth needed for the schema, but it
  follows `signin_guard`. `docs/api/openapi.json` is the committed copy (sorted keys, 2-space
  indent, trailing newline); a test compares them, and `python -m earbrief.web.api --write-schema`
  rewrites the copy.

## Settings

| Name | Where | Default | Meaning |
|---|---|---|---|
| `APPLE_BUNDLE_ID` | box compose (non-secret) | unset | The `aud` Apple tokens must carry. Unset: `/api/v1/session/apple` and `/api/v1/me/apple` answer 404; everything else works. |

`APPLE_BUNDLE_ID` stays unset in `box/docker-compose.box.yml` until the app exists
(`after-merge.md`).

## Module `src/earbrief/apple.py` (B26a)

- `APPLE_ISSUER = "https://appleid.apple.com"`, `APPLE_KEYS_URL = APPLE_ISSUER + "/auth/keys"`.
- `class InvalidAppleToken(Exception)`: one class for every failure, with a short `reason` string
  for logs (never the token).
- `@dataclass(frozen=True) class AppleIdentity: sub: str; email: str | None; email_verified: bool;
  private_relay: bool`. `email` is normalized with `accounts.normalize_email`. `private_relay` is
  true when the `is_private_email` claim is true (bool or `"true"`) or the email ends with
  `@privaterelay.appleid.com`. `email_verified` accepts bool or `"true"`/`"false"`.
- `class AppleKeys`: `__init__(self, fetch: Callable[[], dict], *, clock=time.monotonic)`. `key(kid)`
  returns a `jwt.PyJWK`. It fetches on first use, keeps the keys, and refetches only when `kid` is
  unknown and the last fetch was over 60 s ago. Unknown after that → `InvalidAppleToken("kid")`. A
  fetch error → `InvalidAppleToken("keys")`. `default_fetch()` GETs `APPLE_KEYS_URL` with `httpx`
  (timeout 5 s) and returns the JSON.
- `verify_identity_token(token, *, keys, audience, nonce, now) -> AppleIdentity`:
  - The header's `alg` must be `RS256`, and `kid` must be present.
  - `jwt.decode` with algorithms `["RS256"]`, `audience`, issuer `APPLE_ISSUER`, required claims
    `iss aud exp iat sub`, 60 s leeway, and `now` used as the current time (tests pass a fixed time).
  - `nonce`: the token's `nonce` claim must equal `sha256(nonce).hexdigest()` of the raw nonce the
    client sends. A missing claim or a mismatch → invalid.
  - Any pyjwt error → `InvalidAppleToken`.
- The keys object lives on `app.state.apple_keys`, built in `create_app` from `default_fetch`.
  Tests replace it.

## Account linking `accounts.py` (B26a)

- Migration `0030_apple_sub.py`: `users.apple_sub text UNIQUE` (nullable). Downgrade drops it.
- `apple_signin(conn, identity, *, now) -> int` returns the user id or raises
  `NotInvited` / `AppleConflict`:
  1. A user with `apple_sub = identity.sub` → that user. If `active`, return it; if `invited`,
     activate it as `consume_link` does (`activate`) and return it; any other status → `NotInvited`.
  2. Else, if `email_verified` and not `private_relay` and a user has that email with status
     `active` or `invited`: if that user has a different `apple_sub` → `AppleConflict`; otherwise set
     `apple_sub`, activate if invited, return it.
  3. Else → `NotInvited`. Nothing is written.
  4. **Two first sign-ins at once (EAR-B34).** When two requests for the same user race through
     step 2, both sign in as that user. The one that waits on the row lock finds `apple_sub`
     already equal to its own `sub`, which is not a conflict and not `NotInvited`. A unique
     violation on `users.apple_sub` from the UPDATE is caught in a savepoint. After it, the user
     holding that `sub` is looked up again, as in step 1. A real conflict (another user holds the
     `sub`) still ends as `AppleConflict` or `NotInvited`, as today.
- `link_apple(conn, user_id, identity) -> None`: set `apple_sub` on this user. Raises
  `AppleConflict` if another user holds that `sub`, or this user already holds a different one.
  Linking the same `sub` again is a no-op. The identity's email is not stored.
- Account deletion keeps the `users` row as `deleted`; its UPDATE also sets `apple_sub = NULL`, so
  the `sub` is free again. `account-deletion.md`'s every-table test still passes.

## Routes, B26a

| Method, path | Body | Reply | Errors |
|---|---|---|---|
| `POST /api/v1/signin-link` | `{"email"}` | 202 `{}` always, as the web `/signin` (the web `/signin` POST and this route call one shared function for the limits, the lookup and the send) | 429 |
| `POST /api/v1/session` | `{"link_token"}` | 201 `{"token", "expires_at"}`: `consume_link`, then `create_session(kind="api")` | 401 `invalid_link`, 429 (20/hour per client address, scope `api-session`) |
| `POST /api/v1/session/apple` | `{"identity_token", "nonce"}` | 201 `{"token", "expires_at"}` | 404 when `APPLE_BUNDLE_ID` unset, 401 `invalid_token`, 403 `not_invited`, 409 `apple_conflict`, 429 (same limit as above) |
| `DELETE /api/v1/session` | none | 204: `end_session` on the bearer token | 404 |
| `GET /api/v1/me` | none | 200 `{"email", "status", "apple_linked": bool, "listener": {"name", "started": bool, "time_zone", "delivery"} or null}` | 404 |
| `POST /api/v1/me/apple` | `{"identity_token", "nonce"}` | 204: `link_apple` | 404 when unset, 401 `unauthenticated` for a bad bearer, 401 `invalid_token` for a bad identity token, 409 `apple_conflict` |
| `DELETE /api/v1/me` | none | 204: `account.delete_account`, which also ends every session | 404, 403 `admin` (`CannotDelete("admin")`), 409 `busy` |

The bearer token is the raw session token. Its expiry and renewal are the same as a web session's
(30 days, renewed on use). Only the logs' exception type is ever logged; the identity token and the
bearer token are never logged (EI-8). The access-log filter must redact `Authorization`; it logs no
headers today, and a test holds that.

## Service module `src/earbrief/episodes.py` (B26b)

The web pages' episode logic leaves `app.py` and goes here. The web handlers call these functions,
and their pages and replies do not change (existing tests pass unchanged).

- `class NotFound(LookupError)`: the episode or segment is missing, not published, or not this
  listener's (EI-4: the same answer for all three).
- `published_episode(conn, episode_id, listener_id) -> dict`: today's `_published_episode` query
  (`id, episode_date, audio_url, duration_ms`). It raises `NotFound`, not an HTTP error; the web
  wrapper turns that into its 404 as today.
- `list_episodes(conn, listener_id, *, limit=50) -> list[EpisodeSummary]`: this listener's published
  episodes that have audio, newest `episode_date` first. `EpisodeSummary(id, episode_date, title,
  duration_ms: int | None)`, where the title is `publish.episode_title` as the player shows it.
- `episode_segments(conn, episode_id, listener_id) -> list[SegmentView]`: one per chapter, in order,
  built from `publish.load_segments` and `publish.chapters` as `player_context` does now.
  `SegmentView(segment_id: int | None, title, start_s, end_s, rating: int | None,
  source: Source | None)`. `segment_id`, `rating` and `source` are set for story segments only.
  `Source(title, url)` is the story's lead item, from the same join `_RATED_SEGMENTS` uses. (`get_episode`
  adds `why` to the API's `SegmentOut` by calling `why.segment_why` after `episode_segments`;
  `SegmentView` has no `why`: `docs/specs/segment-why.md`.) It raises `NotFound` as above.
- `rate_segment(conn, episode_id, listener_id, segment_id, rating) -> None`: today's `rate`.
  `rating` must be 1 or -1 (`ValueError` otherwise). `NotFound` if the episode is not this
  listener's published episode or the segment is not one of its story segments. Latest press wins.
- `player_context` and `feedback_context` in `app.py` keep their return shapes but get their data
  from these functions. The web rating routes call `rate_segment`.

## Routes, B26b

Every route needs a bearer (`api_user`) and the user's listener; a user with no listener gets 404
`not_found`. Topics and rules work whether or not the listener has finished onboarding, as
`save_topics` and the account pages do.

| Method, path | Body | Reply | Errors |
|---|---|---|---|
| `GET /api/v1/topics` | none | 200 `{"topics": [{"key", "name", "description", "region": str or null, "region_name": str or null, "chosen": bool}]}` in catalog order (`onboarding.onboarding_topics`, `onboarding.saved_keys`, `region_name`) | 404 |
| `PUT /api/v1/topics` | `{"keys": [str]}` | 200 `{"keys": [...]}`: `onboarding.save_topics`. Unknown keys are dropped, as on the web. The next episode reflects the change (`topic-changes.md`) | 404, 422 `no_topics` (`OnboardingError("no-topics")`) |
| `GET /api/v1/rules` | none | 200 `{"groups": [{"id", "text", "created_at", "from_signup": bool, "rules": [{"index", "text", "active": bool}]}]}`, newest first (`account.rules`). A rule's `text` is what the web shows for it: `Rule.plain()` since EAR-B52 | 404 |
| `POST /api/v1/rules` | `{"text"}` | 201 `{"status": "saved" or "no-rules" or "unparsed", "preference_id", "rule_count"}`: `account.add_rules`, with the model from `app.state` as the web route uses | 404, 422 `empty`, 422 `too_long`, 429 (the web's `rules` scope and key, 5 an hour per user, checked before the model call) |
| `PATCH /api/v1/rules/{preference_id}/{index}` | `{"active": bool}` | 204: `account.set_rule` | 404 (`account.NotFound`, or ids that are not digits) |
| `GET /api/v1/episodes` | none | 200 `{"episodes": [{"id", "date": "YYYY-MM-DD", "title", "duration_s": int or null, "stories": [{"section", "duration_s"}] or null}], "missed": "YYYY-MM-DD" or null}`: `episodes.list_episodes`, at most 50; `stories` and `section`: `story-sections.md`; `missed`: below | 404 |
| `GET /api/v1/episodes/{id}` | none | 200 `{"id", "date", "title", "duration_s", "audio_url", "chapters_url", "segments": [{"segment_id", "title", "start_s", "end_s", "rating", "source": {"title", "url"} or null, "why", "section": {"key", "label"} or null}]}` | 404 (missing, unpublished, another listener's, or a non-digit id) |
| `PUT /api/v1/episodes/{id}/segments/{segment_id}/rating` | `{"rating": 1 or -1}` | 200 `{"segment_id", "rating"}`: `episodes.rate_segment` | 404, 422 for any other rating |
| `PUT /api/v1/me/time-zone` (EAR-B52) | `{"time_zone"}` | 200 `{"time_zone", "delivery"}`: `listeners.set_time_zone` for this listener; `delivery` as in `GET /me` | 404, 422 `time_zone` (`valid_time_zone` false; nothing written) |
| `POST /api/v1/me/shows` (EAR-B52) | `{"opml": str}`, at most `opml.MAX_OPML_BYTES` UTF-8 bytes, checked as `onboarding/about` checks it | 200 `{"added": int}`: `onboarding.import_shows`. As `POST /account/mix/shows`: short transactions of its own (`Transactions`, never `Tx` or `Auth`, which hold one across the model call, decision 0037), the same `import` scope, key and limit, committed first | 404 (not started, or `gone`), 422 `opml`, 422 `no_shows`, 429, 503 `unavailable` |
| `POST /api/v1/me/feed-link` | none | 201 `{"feed_url"}`: `account.new_feed_link`, the URL built as the web builds it. Shown once; the old link keeps its grace period | 404 when the feed is off (`config.serves_feed` false, EI-11) or no listener |

- `duration_s` is `duration_ms // 1000`, null when `duration_ms` is null.
- `audio_url` and `chapters_url` are `media.signed_media_path` for this listener, made absolute with
  `WebConfig.absolute` when `PUBLIC_BASE_URL` is set and left relative (starting `/`) when it is
  not, so an unset base URL breaks nothing (EI-11). The app resolves a relative URL against its API
  base.
  Sign-in needs `PUBLIC_BASE_URL`, so with it unset the whole API is already 404 and this branch is
  defensive only. It is kept so the service functions never assert on the base URL, and is tested
  by calling past the sign-in guard.
- **`missed` (EAR-B50, decision 0039)** is the listener's own local date when that day's episode was due and was not made, else null. `delivery.missed_date(conn,
  listener_id, now, *, by_time_zone) -> date | None`. Null when the listener has a published episode for that date, has a first-episode job
  queued or running, or had not started before the run. Otherwise:
  - `DELIVERY_BY_TIME_ZONE` off: `morning_runs` for today's New York date has `finished_at`, the listener started before its `started_at`, and
    that date is also today for the listener.
  - On: it is 07:00 or later for the listener and they started before 05:00 local that day (the same rule as `missed_listeners`).
  A run that never started or has not finished gives null. The query failing gives null and one logged line without content.
- **`topics[].section` (EAR-B50)** is `{"key", "label"}` or null, from the topic catalog's own `section` and the label in the sections file (`tag()` is for source topics); a file that cannot be read gives null (EI-11).
- Ids in paths are checked as the web checks them (`\d{1,18}`); anything else is 404, not 422.
- No raw feed token appears anywhere except `feed_url` in the feed-link reply (EI-8: never logged).

## Onboarding service and routes, B26c

### Service: `src/earbrief/onboarding.py`

The about step's logic leaves `app.py`. `POST /onboarding/topics` (since EAR-B44) and the API route both call the same
function, and the web page's behaviour, status codes and order of checks do not change.

- `async interpret_setup(client, text_raw, known_topics, arm_topics, *, parse_model, embed_model,
  shows)`: today's `_interpret_setup` moved as is, taking the two model names instead of the
  `WebConfig`. It returns None on no client or any model error, logged as today with no text.
- `submit_about(conn, listener_id, *, want, dont_want, opml_data: bytes | None, time_zone,
  llm, parse_model, embed_model, first_episode_jobs: bool, now) -> str`. It returns the raw feed
  token, shown once. It runs the web's steps 3 and 5-10 in the web's order:
  1. Check the zone with `listeners.valid_time_zone`. On failure raise `OnboardingError("time-zone")`.
  2. Parse `opml_data` (`opml.parse`, `opml.statements`). On `OPMLError` raise `OnboardingError("opml")`.
  3. Build `seed_text` from the chosen topics. With none chosen raise `OnboardingError("no-topics")`.
  4. Call `interpret_setup` synchronously, the way `account.add_rules` calls its model.
  5. Then `set_time_zone`, `complete`, and `jobs.enqueue_first_episode` when `first_episode_jobs`.

  The started check and the rate limit stay in the callers, before this function. The rate limit
  runs after the zone check, as today: the web checks the zone in the route, and the API validates
  it before the limit too, so a bad zone never uses up a try.
- The web route keeps its own messages and status codes for each `OnboardingError`: 400 for a
  bad zone, 400 with the text kept for OPML, and 303 to topics for no topics.

### Routes, B26c

Same auth and listener dependency as B26b.

| Method, path | Body | Reply | Errors |
|---|---|---|---|
| `POST /api/v1/onboarding/about` | `{"want": str = "", "dont_want": str = "", "opml": str or null, "time_zone": str or null}`. `want` and `dont_want` are at most 2000 characters each; `opml` is the file's text, at most `opml.MAX_OPML_BYTES` UTF-8 bytes; a null `time_zone` means `DEFAULT_TIME_ZONE` | 201 `{"feed_url": str or null}`: `submit_about`. `feed_url` is built as the web builds it, and is null when `config.serves_feed` is false (the token is still issued, as on the web). The reply is `no-store` | 404, 409 `already_started` (the listener has started), 409 `topics_needed` (none chosen), 422 `time_zone`, 422 `opml`, 422 for a field over its limit, 429 (the web's `onboarding` scope and key, 5 an hour per user, checked after the zone and before any model call) |
| `GET /api/v1/onboarding/first-episode` | none | 200 `{"state", "message"}` from `jobs.first_episode_state` and `jobs.message`, `no-store` | 404 |

- A second submit racing the first is serialized by `complete`'s `FOR NO KEY UPDATE`. The loser gets a
  fresh token, as on the web; both replies are 201. Only one setup row and one job are written.
- After onboarding, the app uses `GET /me` (`listener.started`), `POST /me/feed-link` for a new link,
  and `PUT /topics` for changes, all from B26b.
- Neither the typed text nor the OPML content is ever logged (EI-8).

### Carried from B26b

`RatingIn.rating` accepts only the JSON integers 1 and -1: a JSON `true`, `false`, float or string is 422 (a before-validator; pydantic's strict mode alone still let `true` through).
