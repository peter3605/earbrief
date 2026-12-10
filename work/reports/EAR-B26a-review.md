# EAR-B26a review report

Verdict: CHANGES
Summary: A clean, well-tested first API slice. apple.py, the account linking, the bearer dependency, the
kind filter, the migration and the schema all match the spec, and the tests would fail if the behaviour
were wrong (targeted run: 103 passed, `== all checks passed`). One invariant conflict comes from the
spec and decision rather than the code, so Peter has to rule on it. There is also one duplication to fix.

Findings:
- [Blocker] src/earbrief/web/api.py:136-145 (`api_user`), docs/specs/api.md "Auth", decision 0016: EI-4
  says "every private route checks its credential and answers 404 when it fails". Every /api/v1 route
  answers 401 `unauthorized` with `WWW-Authenticate: Bearer` instead. The implementer built what the
  spec says. But decision 0016 is the orchestrator's, and it departs from the invariant's literal text.
  BLOCKED.md and STATE.md have no ruling from Peter on it. Only Peter can change anything in
  `docs/invariants.md`. Fix: the orchestrator logs this under "Needs Peter". If Peter accepts 401 for
  a missing or bad bearer token, he records it (for example in EI-4's wording) and this finding closes
  with no code change. If he does not, `api_user` raises `ApiError(404, "not_found")` with no
  `WWW-Authenticate` header. Then update `assert_unauthorized` and the 401 tests in tests/test_api.py,
  the README table and docs/specs/api.md, and regenerate docs/api/openapi.json.
- [Should fix] src/earbrief/web/api.py:187-212: `signin_link` copies the web `/signin` handler's
  limit loop and its send step line for line (app.py ~:1180-1200). Only the mail body is shared. The
  spec says it "sends the same email through the same function and limits", and the conventions want
  this logic in one function, not in two routes. Fix: in app.py, move the limits, `request_signin`
  and the `_send_link` background task into one function, for example
  `request_link(conn, config, raw_email, client_host, now, background) -> bool`. It returns False when
  over the limit. Both routes call it. The web route keeps its 400 for an invalid address: it checks
  `normalize_email` after the function returns True. api.py then no longer imports the private
  `_send_link`.
- [Note] src/earbrief/accounts.py:247-266: two first Apple sign-ins at once for the same user can race
  on the `apple_sub` UNIQUE index. The loser gets a 500, not the wrong account (the tester saw this
  too).
- [Note] src/earbrief/web/api.py:172-174: a failed fetch of Apple's keys becomes 401 `invalid_token`.
  The only log of it is one line at info level ("keys"). During an Apple outage the app shows "bad
  token", and the box's logs barely show the cause. A later story could log `keys` at warning level.
- [Note] src/earbrief/web/api.py:230,256: `create_session` and `create_apple_session` return a
  JSONResponse dict, not the pydantic model the spec's "Common rules" ask for. The schema is still
  right because `response_model` is set.
- [Note] Migration 0030 adds a nullable column and a unique index on `users`, which is small. Its
  downgrade is tested over existing rows. Deleting an account clears `apple_sub`, as the corrected
  spec says.

Invariants checked: EI-3, EI-5, EI-8, EI-9, EI-10 and EI-11 hold. EI-4 holds for isolation, since each
token reads only its own user. Its "answers 404" clause does not hold for the API, as decided in 0016;
Peter must rule. In detail:
- EI-8: tokens are stored hashed, the nonce is compared with `compare_digest`, the access log carries
  no headers, and the marker test covers this.
- EI-11: with `APPLE_BUNDLE_ID` unset the Apple routes are 404; with sign-in off the whole API is 404;
  the worker is untouched.

For the orchestrator: decision 0016's choice of 401 over 404 conflicts with EI-4's wording, which is
Peter's call. Log it under "Needs Peter" before B26b, which builds on the same `api_user`.

## Round 2

Verdict: PASS
Summary: Both round 1 findings are fixed. The targeted run gives 107 passed and `== all checks passed`.
- EI-4: `api_user` now answers 404 `not_found` with no `WWW-Authenticate` header.
- The spec, decision 0016, the README and `docs/api/openapi.json` agree with the code.
- The 401-to-404 test changes are the ones the brief's Changes authorise, and they are no weaker.

Earlier findings:
- [Blocker] EI-4 401 vs 404: fixed. 401 is left only for a bad identity token or link token. The
  proposal to allow 401 is in work/BLOCKED.md for Peter.
- [Should fix] duplicated sign-in limits: fixed. The web `/signin` and `/api/v1/signin-link` both
  call `request_signin_link` (src/earbrief/web/app.py). The limits still run before any lookup, and
  the web keeps its 400. New probes show the two routes share the per-address and per-client limits
  and send the same email.
- [Note] plain-JSON handlers: fixed. Both now return `SessionOut`.

New findings:
- [Should fix] docs/checklists/after-merge.md:62-63: the post-deploy check still says
  `curl -si .../api/v1/me` "answers 401". It now answers 404. Peter would read a correct deploy as
  broken. Fix (orchestrator, who owns the checklists): change the expected result to 404 with body
  `{"error": "not_found"}`. Signed-out and sign-in-off both give 404, but only signed-out has that
  body; with sign-in off the body is `{"detail": "Not Found"}`.
- [Note] src/earbrief/web/api.py:138: the local `unauthorized` now holds a 404 `not_found`. Renaming
  it `not_found` would read truer.
- [Note] With sign-in off, `require_api` answers `{"detail": "Not Found"}`, not `{"error": "not_found"}`.
  That is harmless, but the API's 404 bodies differ.
- The round 1 notes on the `apple_sub` race and the key-fetch log level still stand. Neither needs
  action now.

Invariants checked: EI-3, EI-4, EI-5, EI-8, EI-10 and EI-11 all hold.
For the orchestrator: correct the after-merge curl check (above) before this is committed.
