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
  `accounts.resolve_session(conn, token, kind="api", now=...)`. Missing, malformed, expired, a
  `web` session token, or a user not `active` → 404 `{"error": "not_found"}`, with no
  `WWW-Authenticate` header (EI-4: a private route answers 404 when its credential fails). Cookies
  are never read under `/api/v1`.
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
| `GET /api/v1/me` | none | 200 `{"email", "status", "apple_linked": bool, "listener": {"name", "started": bool, "time_zone"} or null}` | 404 |
| `POST /api/v1/me/apple` | `{"identity_token", "nonce"}` | 204: `link_apple` | 404 when unset or for a bad bearer, 401 `invalid_token` for a bad identity token, 409 `apple_conflict` |
| `DELETE /api/v1/me` | none | 204: `account.delete_account`, which also ends every session | 404, 403 `admin` (`CannotDelete("admin")`), 409 `busy` |

The bearer token is the raw session token. Its expiry and renewal are the same as a web session's
(30 days, renewed on use). Only the logs' exception type is ever logged; the identity token and the
bearer token are never logged (EI-8). The access-log filter must redact `Authorization`; it logs no
headers today, and a test holds that.

## Routes, B26b (outline; detail fixed in the B26b brief)

- `GET /api/v1/topics` lists the catalog with a `chosen` flag. `PUT /api/v1/topics` takes
  `{"keys": [...]}` and calls `onboarding.save_topics`.
- `GET /api/v1/rules`, `POST /api/v1/rules` `{"text"}` (`account.add_rules`, with the web's rate
  limit), `PATCH /api/v1/rules/{preference_id}/{index}` `{"active": bool}` (`account.set_rule`).
- `GET /api/v1/episodes`: the listener's published episodes, newest first, with id, date, title and
  duration. `GET /api/v1/episodes/{id}`: segments with chapter times, sources (title and URL), the
  listener's segment ratings, and an absolute signed audio URL and chapters URL. This is built by a
  new service `src/earbrief/episodes.py`, which the web's `/listen` and feed code then call.
- `PUT /api/v1/episodes/{id}/segments/{segment_id}/rating` `{"rating": 1 | -1}`. The web's `rate`
  moves out of `app.py` into a service, and both call it.
- `POST /api/v1/me/feed-link`: `account.new_feed_link`, returning the feed URL once.

## Routes, B26c (outline)

- Onboarding over the API: the "own words" interpretation (today `_interpret_setup` in `app.py`),
  `complete`, and queueing the first episode move into `onboarding.py`. `POST /api/v1/onboarding/about`
  and `POST /api/v1/onboarding/complete` call them, with the web's limits. The web pages call the
  same functions.
