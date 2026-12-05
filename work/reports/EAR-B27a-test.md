# EAR-B27a test report

Status: PASS
Suite: scripts/ios-test.sh, 59 passed, 0 skipped, 0 failed (last line `== ios checks passed`); scripts/test.sh, pytest 2253 passed, 27 deselected, 0 failed, worker skipped 0 (last line `== all checks passed`)

Done when:
- ios-test.sh generates, builds, tests with no signing, ends `== ios checks passed`: proven by the final full run (exit 0, CODE_SIGNING_ALLOWED=NO)
- Method/path/body of every method: APIClientTests.testEveryMethodSendsRightMethodPathAndBody (literal paths and JSON bodies)
- Bearer on authed calls only: testEveryMethodSendsRightMethodPathAndBody, testNoBearerOnSigninRoutes, TesterAPIClientTests.testBearerIsTheHeldToken
- No token gives notSignedIn and no request: testAuthedCallWithNoTokenThrowsAndMakesNoRequest; TesterAPIClientTests.testEveryAuthedRouteWithNoTokenThrowsNotSignedInAndSendsNothing (all 14 authed routes)
- Status to APIError with code: testStatusMapping, testTransportError, testBadReplyIsDecodingError
- Replies decode from schema-shaped fixtures: testRepliesDecode, testExpiresAtParsesWithAndWithoutFractionAndZone
- signIn saves; signOut/deleteAccount clear even on notFound: testSignIn*SavesTheToken, testSignOut/DeleteAccountClearsTheTokenOnSuccessAndNotFound; Tester*NotFoundThrowsNotFoundAndClears (these assert the throw, which the original tests did not)
- openapi.json check: OpenAPISchemaTests reads the bundled copy (project.yml copies ../docs/api/openapi.json); a renamed path fails XCTUnwrap(paths[route.template]), and a new path with no client route fails the reverse test. Client methods are tied to the same Route table by the literal-path test.
- LinkToken.extract cases: LinkTokenTests (emailed URL, bare, whitespace, no t, junk)
- Nonce helper: AppleSignInTests (32 bytes of URL-safe base64, two differ, SHA-256 known vectors "abc" and "")
- AuthModel: AuthModelTests (no token, signedIn, notFound clears, transport keeps the token and offers a retry, testSentences covers every table row and the fallback)
- EI-8: grep of ios/Earbrief and ios/EarbriefTests for print(, debugPrint(, dump(, NSLog(, os_log(, Logger, OSLog finds nothing
- Ignore files: .gitignore has ios/*.xcodeproj/, ios/build/, ios/Local.xcconfig (git check-ignore confirms); .dockerignore has ios. After both runs `git status --short` shows only the task's source files, with no xcodeproj or build output
- README section and ios/README.md: present and match the brief
- scripts/test.sh passes: yes, see Suite

Also checked: KeychainTokenStore uses kSecClassGenericPassword, service dev.peterho.earbrief.session and kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly. scripts/ios-test.sh is executable and is not called by scripts/test.sh or .github/. project.yml has no packages (its only dependency is the Earbrief target).

Deviations judged: a separate sentence for pasted junk is fine, because it is not an APIError and the table does not cover it. linkApple and appleFailed are needed by the spec's Settings control and the Apple button. Returning the expiry Date keeps the token out of the view layer, which fits EI-8. All three fit the spec.

Tests added:
- ios/EarbriefTests/TesterAddedTests.swift (19 tests): every authed route with no token; signOut clears the token on transport error; deleteAccount keeps it on transport error and admin; Apple 404 saves nothing (EI-11); base URL with a trailing slash; AuthModel signOut when the server throws, 503 at launch keeps the token, Apple 404 shows "Something went wrong", not_invited, Apple success, linkApple refreshes me, apple_conflict, appleFailed, admin delete, the junk-paste sentence, messages never echo a token
- ios/EarbriefTests/TestSupport.swift: FakeAPI gains signOutResult (default success, so existing tests are unchanged)

Failures: none

Beyond the brief:
- Spec ambiguity (low): "an earbrief-hosted URL with t=" is built as host == "earbrief" (e.g. earbrief://earbrief/...). So https://earbrief.peterho.dev/<other path>?t=... is rejected. The emailed /signin/confirm link works on any host. Orchestrator to confirm the intended reading.
- UX (low): cancelling the Apple sheet calls appleFailed and shows "Sign in with Apple did not work", even though the listener chose to cancel.
Notes: scripts/test.sh pytest took about 30 minutes.
