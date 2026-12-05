# EAR-B27a review report

Verdict: PASS
Summary: A clean, small SwiftUI client that matches the spec. It covers all 18 routes, keys and
optionals match openapi.json exactly (MeOut, TopicOut, SegmentOut, AboutIn and others), and the
schema test runs in both directions. Swift 6 with complete strict concurrency builds. The protocol
and value types are Sendable, AuthModel is @MainActor @Observable, and the only @unchecked Sendable
types are lock-guarded or test-only. Nothing logs, and APIError carries only status and error codes.

Findings:
- [Should fix] ios/Earbrief/Views/SignInView.swift:49 and SettingsView.swift:53: cancelling Apple's
  sheet calls `auth.appleFailed()`, so the listener sees "Sign in with Apple did not work" after
  choosing to cancel. Fix: add a pure `AppleSignIn.isCancel(_ error: Error) -> Bool` that returns
  `(error as? ASAuthorizationError)?.code == .canceled`. In both `handleApple` functions, on
  `.failure(let error)` where `isCancel(error)` is true, return without calling `appleFailed()`.
  Keep `appleFailed()` for other failures and for a missing identity token. Unit test `isCancel`
  with `ASAuthorizationError(.canceled)` (true) and `ASAuthorizationError(.failed)` (false).
- [Note] TokenStore.swift:42: `SecItemAdd`'s status is ignored. If it ever fails, `signIn` still
  returns, then `me()` throws notSignedIn and the listener sees "Something went wrong". It fails
  safe and needs no change now.
- [Note] TokenStore.swift: Keychain items outlive deleting the app, so a reinstall reuses the old
  session until it expires or `me()` answers 404. That is safe (EI-4), and it is the usual behaviour.
- [Note] LinkToken.swift:17 (tester's finding): only the literal host `earbrief` counts as
  "earbrief-hosted". This does not block. Every token pasted in goes only to the configured API,
  so accepting more or fewer URLs cannot leak a token. The emailed link (`/signin/confirm?t=`,
  app.py:436, also used for invite links) works on any host. No URL scheme is registered yet, so
  this branch is for later.
- [Note] Deviations: all three are accepted, none blocks. (1) Pasted junk gets its own sentence.
  It is not an APIError, so the table does not cover it, and the sentence never echoes the input.
  (2) `linkApple` and `appleFailed` are needed for the spec's Settings control and the Apple
  button. (3) `signIn` returns the expiry Date, which keeps the token out of the view layer (EI-8).
  Returning an empty view when hosted by XCTest is a sensible guard.
- [Note] AuthModel.swift:96: if `linkApple` succeeds but the `me()` that follows fails, the
  listener sees an error even though the link was made. A retry shows the right state. No action.

Invariants checked: EI-4 (only the app's own bearer is sent; a 404 on `me` clears the token and
signs out), EI-8 (token kept only in the Keychain with AfterFirstUnlockThisDeviceOnly; no
print/os_log/Logger anywhere; no token or body in errors or messages), EI-11 (no server change;
an Apple 404 shows "Something went wrong" and saves nothing), EI-1/2/3/5/9/10 not touched. All
hold.
For the orchestrator: (1) docs/checklists/after-merge.md: the EAR-B27 items were appended under
the "## EAR-66" heading. Give them their own "## EAR-B27: iOS app" heading. Their content matches
what was built: bundle id `dev.peterho.earbrief`, the applesignin entitlement, an empty team. The
subscribe-links item is B27b's work, so it belongs there. (2) Decide whether "earbrief-hosted URL"
in docs/specs/ios-app.md means the `earbrief` app host or `*.peterho.dev`, and say which in the
spec before B27b registers a URL scheme.
