# 0016: The JSON API and Sign in with Apple

Date: 2026-12-05. Story: EAR-B26 (built in three parts, B26a to B26c). Spec: `docs/specs/api.md`.

## Context

The iOS app (EAR-B27 on) needs a JSON API. DESIGN §18.11 fixes the outline: `/api/v1`, bearer
tokens from `sessions` with `kind = 'api'`, Sign in with Apple merged with email accounts by verified
email, a private relay address kept separate unless the user links it while signed in, and the same
service functions as the web pages. Peter added `pyjwt[crypto]` (886276a) for the token check.

## Decision

- **One router, `src/earbrief/web/api.py`,** mounted by `create_app`. Every handler is thin: it
  parses JSON, calls a service function in `src/earbrief/*.py` and shapes the reply. Logic still in
  web route handlers (episode detail, rating, onboarding's interpretation) moves into service modules
  and the web pages are changed to call them.
- **Auth is `Authorization: Bearer <token>` only.** Cookies are ignored under `/api/v1`, so no
  same-origin check is needed there. An `api` session works only as a bearer token and a `web`
  session only as a cookie (`resolve_session` gains a `kind` filter; every session today is `web`,
  so the web pages behave as before).
- **A missing or bad bearer token gets 404 JSON `{"error": "not_found"}`**, with no
  `WWW-Authenticate` header, as EI-4 requires of every private route. (First written as 401; the
  EAR-B26a review found that departs from EI-4, which is Peter's. 401 is proposed to him under
  "Needs Peter"; until he rules, the API follows the invariant.) A failed sign-in attempt (a bad
  identity token or link token on the session routes) is not a failed credential on a private
  route and keeps its 401 `invalid_token` / `invalid_link`.
- **When sign-in is off** (the same `signin_guard` as the web), every `/api/v1` route answers 404.
- **Apple sign-in is off unless `APPLE_BUNDLE_ID` is set** (the token's `aud`). Unset: the Apple
  routes answer 404, and magic-link sign-in over the API still works (EI-11).
- **Apple never creates an account.** The product is invite-only. An Apple identity signs in only if
  its `sub` is already linked, or its email is verified, is not a private relay address, and matches
  an `active` or `invited` user (an invited user is activated, as a used invite link does). Anything
  else gets 403 `not_invited`, and nothing is stored. A private relay user signs in by magic link
  first, then links Apple while signed in.
- **Apple's keys** come from `https://appleid.apple.com/auth/keys` through `httpx`, cached in the
  process, refetched when a token names an unknown `kid` (at most once a minute). The fetch is
  injectable, so tests use a locally generated RSA key and no network.
- **The magic link over the API** uses the same emailed link. The app takes the `t=` token and posts
  it to `/api/v1/session`. Opening the link in the app needs universal links (associated domains),
  which is signing work for Peter, so it goes in `after-merge.md`. Until then a listener can copy the
  link in.
- **The OpenAPI schema is served at `/api/v1/openapi.json`** and holds only `/api/v1` routes. A
  copy is committed at `docs/api/openapi.json`, and a test fails if the two differ. The framework's
  default `/openapi.json` and `/docs` are turned off; they listed only `/healthz`.
- **Listening events go to EAR-B28,** which creates their table. The story lists them under B26, but
  an endpoint with nowhere to write would be dead code.

## Options considered

- Apple sign-in creating a waitlisted user. This would add people to the waitlist without the
  waitlist page's consent text. Rejected; the app can send people to the waitlist page instead.
- PyJWT's `PyJWKClient`. It fetches with urllib and caches on its own terms, which is harder to stub
  and has no rate guard. A small cache around `httpx` with `jwt.PyJWK` is simpler to test.
- Cookie and bearer both accepted on the API. A cookie would bring CSRF back. Rejected.

## Revisit if

Apple sign-in should open the waitlist, or a web client other than the site needs the API.

## Changes

- 2026-12-08 (EAR-B26d): Peter amended EI-4 on 2026-12-06. A missing or bad bearer on `/api/v1`
  now gets 401 `{"error": "unauthenticated"}` with `WWW-Authenticate: Bearer`. The code is new and
  distinct so the app can tell a dead session from a rejected Apple identity token (`invalid_token`).
  Not owned, no listener and sign-in off stay 404. Spec: `docs/specs/api.md`, "Common rules".
