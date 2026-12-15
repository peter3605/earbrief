# EAR-B26d: Answer 401 for a missing or bad bearer token on /api/v1

Story: https://www.notion.so/42e074d920fe813187cace799b59b2d3
Depends on: EAR-B26c (done)

## Goal
Today a missing or bad bearer token on `/api/v1` gets 404, so the iOS app cannot tell "sign in
again" from "gone". Peter amended EI-4 for `/api/v1` only. After this task a dead session gets 401
`{"error": "unauthenticated"}` with `WWW-Authenticate: Bearer`, and the app signs out on that reply
from any call.

## Context to read
- `docs/invariants.md` EI-4: the amended text. Web pages keep 404.
- `docs/specs/api.md`, "Common rules": the **Auth** bullet, rewritten for this task. It is the
  contract. Also note the `POST /api/v1/me/apple` row.
- `docs/decisions/0016-api-and-apple-sign-in.md`, last entry under `## Changes`: why the code is
  `unauthenticated` and not `invalid_token`.
- `docs/specs/ios-app.md`, "Sign-in (B27a)": the new "Any call signs out on 401 `unauthenticated`"
  bullet under `AuthModel`.
- `src/earbrief/web/api.py`: `api_user` (the one place the bearer is checked), `ApiError`, and
  the schema builder with `--write-schema`.
- `tests/test_api.py`, `tests/test_api_listener.py`, `tests/test_api_listener_isolation.py`,
  `tests/test_api_onboarding.py`, `tests/test_api_probes.py`, `tests/test_listen_events.py`: the
  existing tests that expect 404 for a bad bearer.
- `ios/Earbrief/API/APIClient.swift`, `ios/Earbrief/Auth/AuthModel.swift`, and their tests in
  `ios/EarbriefTests/`.
- `README.md`, "The JSON API (EAR-B26)" (the auth paragraph and the `/me/apple` row) and "The iOS
  app (EAR-B27)".

## What to build
**Server.**
- `api_user` answers 401 `{"error": "unauthenticated"}` with the header `WWW-Authenticate: Bearer`
  in every case where it answers 404 today. These cases are: no header, not a Bearer scheme, an
  empty token, a token over `_MAX_TOKEN`, an unknown token, an expired or ended session, a `web`
  session token, and a user who is not `active`.
- Leave these unchanged. With a valid bearer, another listener's object or a missing one stays 404
  `not_found`. A user with no listener (`api_listener`) stays 404. Non-digit ids stay 404. Sign-in
  off (`signin_guard`) stays 404 for the whole API, checked before the bearer.
- Make sure the header reaches the client. If `ApiError` and its handler cannot carry headers
  today, give them that.
- The schema documents the 401 (`unauthenticated`) response on every route that depends on
  `api_user`. Regenerate `docs/api/openapi.json` with
  `uv run python -m earbrief.web.api --write-schema`.

**Tests.**
- Every existing test that asserts 404 for a missing or bad bearer now asserts 401, the body and
  the header. Change only those assertions. Do not delete or loosen any other check (deleting or
  weakening a test needs Peter).

**iOS.**
- When any call that sent a bearer gets 401 with code `unauthenticated`, `APIClient` clears the
  `TokenStore` and reports it through one hook. `AuthModel` subscribes and moves to `.signedOut`.
  The call still throws `unauthorized("unauthenticated")`.
- Other 401 codes (`invalid_token`, `invalid_link`) do not sign out.
- Keep the existing `notFound` from `me()` at launch clearing the token. It still happens when
  sign-in is turned off.

**Docs.** Update the README rows and paragraphs that say a bad bearer gets 404.

## Out of scope
- Any web (cookie) route, the feed, audio or admin: they keep 404.
- A refresh-token flow, retries, or any new UI text.
- The other B26a follow-ups (EAR-B34).

## Done when
- [ ] Each failure case listed under "Server" gets 401 `{"error": "unauthenticated"}` with
  `WWW-Authenticate: Bearer` on at least `GET /api/v1/me`, `GET /api/v1/episodes`,
  `DELETE /api/v1/session` and `POST /api/v1/listen-events`. A parametrized test in
  `tests/test_api.py` covers these.
- [ ] A valid bearer for listener B asking for listener A's episode, rule or rating still gets 404
  `not_found` with no `WWW-Authenticate` header (`tests/test_api_listener_isolation.py`).
- [ ] A user with no listener gets 404 on a listener route. With sign-in off, the API gets 404
  even with no bearer. Both are tested.
- [ ] `POST /api/v1/me/apple` with a valid bearer and a bad identity token still gets 401
  `invalid_token`. With a bad bearer it gets 401 `unauthenticated`. Both are tested.
- [ ] A web route with a bad cookie still gets 404, checked by an existing or new test.
- [ ] `docs/api/openapi.json` is regenerated and shows the 401 on bearer routes. The schema test
  passes.
- [ ] iOS: an `APIClientTests` test shows that a 401 `unauthenticated` on a non-`me` call (for
  example `episodes()`) clears the token store and fires the hook. Another test shows that 401
  `invalid_token` from `linkApple` does neither. An `AuthModelTests` test shows the model goes
  `.signedIn` → `.signedOut` on the hook.
- [ ] README updated: "The JSON API (EAR-B26)" (auth paragraph, `/me/apple` and other rows) and
  "The iOS app (EAR-B27)" if it describes sign-out.
- [ ] `scripts/test.sh --shard 1/5` ... `5/5` each end `== all checks passed`, and
  `scripts/ios-test.sh` ends `== ios checks passed`.

## After merge (Peter)
Add to `docs/checklists/after-merge.md`: on a signed build, sign in on two devices, delete nothing,
then sign out on one. Wait until that app's session is ended or expired, then open the app and pull
to refresh. It should return to the sign-in screen, not show an error. The implementer adds this
line.

## Paid calls
none

## Invariants
- EI-4 (amended): 401 only for a failed bearer on `/api/v1`. Ownership failures stay 404, so a
  valid token learns nothing about another listener's ids.
- EI-8: the 401 reply and any log line carry no token. The iOS hook does not log the token.
- EI-11: no new setting. Sign-in off still means 404 for the whole API.
