# EAR-B26d test report

Status: PASS
Suite: scripts/test.sh --shard 1/5..5/5, 2458 passed, 0 skipped, 0 failed (163/503/588/795/409; shard 4 reports 27 deselected); each ended `== all checks passed`. scripts/ios-test.sh ended `== ios checks passed`.

Done when:
- Each bearer failure case -> 401 `unauthenticated` + `WWW-Authenticate: Bearer` on me/episodes/DELETE session/listen-events: proven by test_each_bearer_failure_is_401_unauthenticated (tests/test_api.py, 9 cases x 4 routes); widened to every bearer operation in the served schema by test_every_bearer_operation_answers_401_without_a_good_bearer (new)
- Listener B on A's episode, rule, rating -> 404 `not_found`, no header: test_a_second_listener_cannot_see_rate_or_toggle_the_firsts_things (test_api_listener.py), test_a_second_listener_cannot_rate_the_firsts_segment_through_its_own_* (test_api_listener_isolation.py)
- No listener -> 404; sign-in off -> 404 with no bearer: test_a_user_with_no_listener_is_404 / _is_a_404 (existing). The existing sign-in-off tests only sent a valid bearer, so I added test_with_signin_off_every_path_is_404_even_with_no_bearer and test_a_user_with_no_listener_stays_404_with_no_challenge
- /me/apple: valid bearer + bad identity token -> 401 invalid_token; bad bearer -> 401 unauthenticated: test_me_apple_tells_a_bad_bearer_from_a_bad_identity_token
- Web route with a bad cookie -> 404: test_an_api_token_sent_as_the_web_cookie_is_no_session (test_api.py), deleted user's cookie in test_api_deletion_empties_every_keyed_table_* (test_api_probes.py)
- openapi.json regenerated, 401 on bearer routes: test_the_committed_schema_equals_the_served_one, test_the_schema_declares_the_401_for_a_bad_bearer (3 routes); every operation with `security` is checked by test_every_bearer_operation_declares_the_401_in_the_schema (new)
- iOS: testUnauthenticatedOnAnyCallClearsTheTokenAndFiresTheHookOnce, testInvalidTokenFromLinkAppleNeitherSignsOutNorFiresTheHook (APIClientTests), testTheUnauthenticatedHookMovesSignedInToSignedOut (AuthModelTests). The old notFound-at-launch test (testNotFoundFromMeClearsTokenAndSignsOut) is still there and passes
- README updated: checked in the diff (auth paragraph, /me/apple row, iOS section)
- Shards 1-5 and ios-test: run by me, last lines quoted above

Review of changed tests: every edit in the 7 test files moves a bad-bearer assertion from 404/not_found/no-header to 401/unauthenticated/`Bearer`, or adds a "no WWW-Authenticate" check to an ownership 404. Nothing was deleted or loosened. test_api_onboarding's old name said "or no listener", but its body never had a no-listener case, so the rename hides nothing. The schema probe flips `"401" not in` to `"401" in`, as the brief asks.

Tests added:
- tests/test_api_b26d_probes.py: every bearer operation in the schema answers 401 with no bearer or a bad one, and declares the 401 as ErrorOut; with sign-in off every path is 404 with no challenge, with no bearer and with a bad one (all 3 switches); no listener and a non-digit id with a good bearer stay 404 with no header; EI-8: a bad bearer appears in neither the 401 reply nor any log line
- ios/EarbriefTests/APIClientTests.swift: invalid_link from signIn while a token is held neither clears it nor fires the hook; 401 invalid_token, 401 with no body, 404 and 403 on episodes() neither clear nor fire
- ios/EarbriefTests/AuthModelTests.swift: real APIClient + AuthModel; after a good launch, a 401 unauthenticated on episodes() moves the model to .signedOut and clears the token

Failures: none

Beyond the brief: stale module docstrings in tests/test_api.py and tests/test_api_probes.py (cosmetic; fixed in fix round 1).
Notes: shards took 4-6 minutes each. 27 tests deselected in shard 4, presumably the live-only marker.

## Fix round 1
Status: PASS
Suite: scripts/test.sh --shard 1/5..5/5, 2458 passed, 0 skipped, 0 failed (163/503/588/795/409; 27 deselected in shard 4); each ended `== all checks passed`. scripts/ios-test.sh ended `== ios checks passed` (full run, and AuthModelTests alone: 23 passed).
- linkApple / deleteAccount on 401 `unauthenticated`: AuthModel catches it before the catch-all and sets `.signedOut`, message nil. testUnauthenticatedFromLinkAppleIsSignedOutWithNoError and testUnauthenticatedFromDeleteAccountIsSignedOutWithNoError could fail: FakeAPI does not fire the hook, so without the new catch the state stays `.signedIn` and `message` is "Something went wrong. Try again." Both assertions would fail.
- Added testARealClient401OnLinkAppleOrDeleteAccountSignsOutWithNoMessage (AuthModelTests): real APIClient + AuthModel, hook fires and then the call throws; the test checks `.signedOut`, message nil, token cleared and onSessionEnd called exactly once for each call. Passes.
- Docstrings of tests/test_api.py and tests/test_api_probes.py now describe the 401 cases. Checked.
- No regressions: the full Python and iOS suites are green. The only app code changed this round is AuthModel.swift (the new catches in linkApple and deleteAccount).

