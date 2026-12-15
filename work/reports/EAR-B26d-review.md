# EAR-B26d review report

Verdict: CHANGES
Summary: The server change is small and correct. `api_user` is the only place that answers 401, ownership, no-listener and non-digit ids stay 404, `signin_guard` still runs first, and the schema and docs match. The test edits only change bad-bearer assertions from 404 to 401 and add checks. One iOS path breaks the spec's "views show nothing extra" rule.

Findings:
- [Blocker] ios/Earbrief/Auth/AuthModel.swift `linkApple(...)` (catch-all `catch { message = ... }`) and `deleteAccount()` (final `catch`): on 401 `unauthenticated` the hook first moves the model to `.signedOut`. The catch-all then sets `message` to "Something went wrong. Try again.", and `SignInView` shows `auth.message` in red (SignInView.swift:41). So a dead session that taps "Link Apple" or "Delete account" in Settings lands on the sign-in screen with an error. That contradicts docs/specs/ios-app.md ("Views show nothing extra: the sign-in screen is the message") and the brief's after-merge check ("not show an error"). Fix: in both methods, add `catch APIError.unauthorized("unauthenticated") { }` before the catch-all, as `refresh()` already does, so `message` stays nil. Add an AuthModelTests test for each path: FakeAPI returns `.unauthorized("unauthenticated")` from `linkApple`/`deleteAccount` and fires `api.unauthenticated`, and the test asserts `state == .signedOut` and `message == nil`. FakeAPI will need a configurable result for those two calls if it lacks one.
- [Should fix] tests/test_api.py:1-9 and tests/test_api_probes.py:1-10: the module docstrings still say "the 404 cases (no header, malformed, ...)" and "the schema declares no 401 for a bad bearer". Both are now false (the tester flagged this). Fix: change them to describe the 401 `unauthenticated` cases and "the schema declares the 401 for a bad bearer".
- [Note] AuthModel.swift `signOut()`: if `DELETE /session` gets 401 `unauthenticated`, the hook calls `onSessionEnd` and then `signOut()` calls it again. This is harmless as long as clearing the queue and downloads is idempotent, which it appears to be.
- [Note] APIClient.swift:280: `tokens.clear()` clears whatever token is held now, not the one the failed request sent. A slow request with an old token that comes back 401 just after a fresh sign-in would clear the new token. This is unlikely. Comparing the sent token with `tokens.load()` before clearing would close it, but the brief does not ask for it.
- [Note] src/earbrief/web/api.py: FastAPI reads the JSON body before it resolves dependencies, so malformed JSON with a bad bearer still gets 422, not 401. This is unchanged from before, so a dead session is still recognised on any well-formed call.

Invariants checked: EI-4 (as amended), EI-8, EI-10 (no migration) and EI-11 all hold.
- EI-4: the 401 comes only from `api_user` on `/api/v1`. `api_listener`, `_id` and ownership checks still answer 404 with no `WWW-Authenticate`, and web pages are untouched.
- EI-8: no token is in the reply or in logs (tester probe), and the iOS hook logs nothing.
- EI-11: there is no new setting, and with sign-in off the whole API is 404 before the bearer check (tester probe, all switches).
For the orchestrator: none

## Fix round 1

Verdict: PASS
- Blocker fixed: in AuthModel.swift, `linkApple` (line 113) and `deleteAccount` (line 168) now catch `APIError.unauthorized("unauthenticated")` before the catch-all and set `.signedOut` with `message` nil. The sign-in screen shows no error, as the spec asks. testUnauthenticatedFromLinkAppleIsSignedOutWithNoError and ...FromDeleteAccount... would fail without the catches, because FakeAPI does not fire the hook. The tester's real-client probe also checks that the token is cleared and `onSessionEnd` runs exactly once.
- Should-fix fixed: the module docstrings of tests/test_api.py and tests/test_api_probes.py now describe the 401 cases.
- Nothing new is wrong. This round changed only AuthModel.swift, the tests and the docstrings. The server, schema and invariants are as reviewed in round 1. Earlier notes (a double `onSessionEnd` in `signOut`, `tokens.clear()` racing a fresh sign-in) stand as notes.
- [Note] AuthModel.swift:113/168: the new catches set `.signedOut` without calling `onSessionEnd` and rely on the client's hook having already done it. That is true for the real `APIClient`. A future `EarbriefAPI` that throws `unauthenticated` without firing the hook would skip clearing the queue and downloads.

Invariants checked: EI-4, EI-8, EI-10 (no migration), EI-11 all hold.
For the orchestrator: none
