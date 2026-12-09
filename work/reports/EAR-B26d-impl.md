# EAR-B26d implementation report

Status: DONE
Summary: `api_user` now answers 401 `{"error":"unauthenticated"}` + `WWW-Authenticate: Bearer` for every bad-bearer case; ownership/no-listener/non-digit/sign-in-off stay 404. Schema declares the 401 on all bearer routes. iOS `APIClient` clears the token and fires one `UnauthenticatedHook` on 401 `unauthenticated` from any bearer call; `AuthModel` subscribes and goes `.signedOut`.

Files changed:
- src/earbrief/web/api.py (changed): 401 in `api_user` (ApiError already carried headers); `_responses(401, ...)` on bearer routes; docstring
- docs/api/openapi.json (changed): regenerated with --write-schema
- tests/test_api.py, test_api_listener.py, test_api_listener_isolation.py, test_api_onboarding.py, test_api_probes.py, test_listen_events.py, test_listen_events_probes.py (changed): bad-bearer assertions 404 -> 401 + body + header; new parametrized test (9 cases x 4 routes) and `/me/apple` test in test_api.py; isolation tests assert no WWW-Authenticate
- ios/Earbrief/API/APIClient.swift, ios/Earbrief/Auth/AuthModel.swift (changed): hook, clear-on-401, subscription; `unauthorized("unauthenticated")` from `me()` at launch/refresh gives signedOut with no error; notFound branch kept
- ios/EarbriefTests/TestSupport.swift (changed): FakeAPI gets `unauthenticated` hook (protocol requirement)
- ios/EarbriefTests/APIClientTests.swift, AuthModelTests.swift (changed): new tests
- README.md (changed): JSON API auth paragraph, `/me/apple` row, iOS section
- docs/checklists/after-merge.md (changed): EAR-B26d line

Done when:
- 401 cases on me/episodes/session DELETE/listen-events: test_each_bearer_failure_is_401_unauthenticated (tests/test_api.py)
- Listener isolation stays 404, no header: test_api_listener_isolation.py, test_api_listener.py
- No listener 404; sign-in off 404: test_a_user_with_no_listener_is_404, test_with_signin_off_the_whole_api_is_404 (existing, still pass)
- /me/apple: test_me_apple_tells_a_bad_bearer_from_a_bad_identity_token
- Web bad cookie 404: test_an_api_token_sent_as_the_web_cookie_is_no_session (existing)
- Schema: regenerated; test_the_schema_declares_the_401_for_a_bad_bearer and the committed-copy test pass
- iOS: testUnauthenticatedOnAnyCallClearsTheTokenAndFiresTheHookOnce, testInvalidTokenFromLinkAppleNeitherSignsOutNorFiresTheHook, testTheUnauthenticatedHookMovesSignedInToSignedOut, testUnauthenticatedFromMeAtLaunchIsSignedOutWithNoError
- README updated
- Shards: see below

Tests: scripts/test.sh --shard 1/5..5/5 each ended `== all checks passed` (shard times 417s, 354s, 459s, 320s, 289s; none hit the cap). Shard 5 first failed on tests/test_listen_events_probes.py (an extra 404 assertion I had missed); fixed and re-ran: final line `== all checks passed`. `scripts/ios-test.sh` ended `== ios checks passed`.
Migrations: none
Paid calls: none
Tests whose expected result changed: test_api.py protected-route/inactive-user tests, test_api_listener.py bad-bearer test, test_api_onboarding.py bad-credential test, test_listen_events.py and test_listen_events_probes.py bad-bearer assertions, test_api_probes.py (deleted user's bearer, web cookie as bearer, schema 401 test): bad bearer is now 401 per the brief. Renamed three tests to say 401. test_api_onboarding no-listener case unchanged.
Deviations from the brief: none. (Added `unauthenticated` to the `EarbriefAPI` protocol so `AuthModel` can subscribe; FakeAPI in TestSupport updated.)
Questions for the orchestrator: none

## Fix round 1
Status: DONE
- Blocker: `AuthModel.linkApple` and `deleteAccount` now catch `APIError.unauthorized("unauthenticated")` before the catch-all and set `.signedOut` with no message. New tests in AuthModelTests.swift: testUnauthenticatedFromLinkAppleIsSignedOutWithNoError, testUnauthenticatedFromDeleteAccountIsSignedOutWithNoError (assert `.signedOut` and `message == nil`).
- Should-fix: module docstrings of tests/test_api.py (401 `unauthenticated` cases) and tests/test_api_probes.py ("declares the 401") corrected.
- Notes not acted on, as instructed.
- Tests: scripts/test.sh --shard 1/5..5/5 each last line `== all checks passed`; scripts/ios-test.sh last line `== ios checks passed`.
