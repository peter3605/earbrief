# Spec: the iOS app (`ios/`)

Decision: `docs/decisions/0017-ios-app.md`. API: `docs/specs/api.md` and `docs/api/openapi.json`.
Built in parts: B27a (project, API client, sign-in, settings), B27b (onboarding, topics, rules,
episode list), then B28 (player, listening events) and B30 (sources and why).

The app is thin. It shows what the API returns and sends what the listener does. It never decides
anything the server decides (eligibility, ranking, limits, who may sign in).

## Layout (B27a)

```
ios/
  project.yml                 XcodeGen: targets Earbrief (iOS app) and EarbriefTests (unit tests)
  Earbrief/
    App/                      EarbriefApp.swift, RootView.swift
    API/                      APIClient.swift, Models.swift, APIError.swift, TokenStore.swift
    Auth/                     AuthModel.swift, AppleSignIn.swift, LinkToken.swift
    Views/                    SignInView.swift, SettingsView.swift, ...
    Earbrief.entitlements     com.apple.developer.applesignin = [Default]
  EarbriefTests/
scripts/ios-test.sh
```

- `project.yml` has:
  - `name: Earbrief`, `options.deploymentTarget.iOS: "17.0"`, and Swift 6 language mode if the
    toolchain builds cleanly with it (otherwise Swift 5 with strict concurrency set to complete).
  - Bundle id `dev.peterho.earbrief`, `DEVELOPMENT_TEAM` empty, and an `Earbrief` scheme that runs
    the `EarbriefTests` target.
  - Info.plist properties set in `project.yml`:
    - `EarbriefAPIBaseURL = $(EARBRIEF_API_BASE_URL)`, default `https://earbrief.peterho.dev`;
    - `NSAppTransportSecurity` with an exception domain `localhost` that allows insecure loads;
    - the display name `Earbrief`.
  - The Debug config includes `Local.xcconfig` if present (an optional include) so a developer can
    set `EARBRIEF_API_BASE_URL`.
- The `EarbriefTests` resources include `../docs/api/openapi.json`.
- `.gitignore` gains `ios/*.xcodeproj/`, `ios/build/` and `ios/Local.xcconfig`. `.dockerignore`
  gains `ios`.

## `scripts/ios-test.sh` (B27a)

- `set -euo pipefail`. Run from anywhere: `cd` to the repo's `ios/`.
- Fail with a clear one-line message if `xcodegen` or `xcodebuild` is missing.
- `xcodegen generate --quiet`.
- Pick the first available iPhone simulator's UDID from `xcrun simctl list devices available`.
- `xcodebuild test -project Earbrief.xcodeproj -scheme Earbrief -destination "id=<udid>"
  -derivedDataPath build/DerivedData CODE_SIGNING_ALLOWED=NO`, quiet enough to read.
- The last line on success is `== ios checks passed`. On failure it exits non-zero, naming the step.
- It is not called by `scripts/test.sh` or by CI.

## API client (B27a)

- `protocol EarbriefAPI: Sendable` holds every route as an `async throws` method. `APIClient`
  implements it over `URLSession`, and view models depend only on the protocol.
- The client covers every route in `docs/api/openapi.json`. That is all of B26a, b and c, so the
  later screens and B28 need no client changes for existing routes:
  - `requestSigninLink(email:)`, `signIn(linkToken:)`, `signInWithApple(identityToken:nonce:)`,
    `signOut()`, `me()`, `linkApple(identityToken:nonce:)`, `deleteAccount()`
  - `topics()`, `setTopics(_:)`
  - `rules()`, `addRule(text:)`, `setRule(preferenceID:index:active:)`
  - `episodes()`, `episode(id:)`, `rate(episodeID:segmentID:rating:)`, `newFeedLink()`
  - `onboardingAbout(want:dontWant:opml:timeZone:)`, `firstEpisode()`
- `Models.swift` holds `Codable` structs matching the schema's replies. JSON keys are snake_case and
  are mapped explicitly or with `convertFromSnakeCase`. Dates such as `"2026-12-05"` stay `String`,
  and `expires_at` is decoded with ISO 8601.
- Every call except the sign-in routes, `signin-link` and the schema sends
  `Authorization: Bearer <token>` from the `TokenStore`. With no token held, such a call throws
  `APIError.notSignedIn` without touching the network.
- `APIError` cases:
  - `notSignedIn`;
  - `notFound` (404);
  - `unauthorized(code)` (401);
  - `forbidden(code)` (403);
  - `conflict(code)` (409);
  - `invalid(code?)` (422);
  - `rateLimited` (429);
  - `server(status)` (other non-2xx);
  - `transport` (URLSession error);
  - `decoding`.
  The code comes from a `{"error": "..."}` body when there is one. No case carries the token, the
  request body or the response body.
- `TokenStore` protocol: `load() -> String?`, `save(_:)`, `clear()`.
  - `KeychainTokenStore` uses `kSecClassGenericPassword`, service `dev.peterho.earbrief.session`,
    and `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`.
  - `MemoryTokenStore` is for tests and previews.
  - `signIn` and `signInWithApple` save the returned token. `signOut` and `deleteAccount` clear it,
    even when the call fails with `notFound`.
- Nothing prints or logs a token, an identity token, a link token or an email (EI-8).

## Sign-in (B27a)

- `LinkToken.extract(from:) -> String?` accepts:
  - the emailed URL (any host, path ending `/signin/confirm`, query `t=`);
  - a URL whose host is literally `earbrief` (kept for a future app URL scheme, `earbrief://earbrief?t=`) with `t=`. No other host or path is accepted;
  - a bare token (URL-safe base64 characters, 20 to 200 long).
  It trims whitespace and returns nil for anything else.
- `AppleSignIn`:
  - makes a raw nonce of 32 random bytes from `SecRandomCopyBytes`, as URL-safe base64;
  - sets `ASAuthorizationAppleIDRequest.nonce` to its SHA-256 hex (CryptoKit) and requests the
    `email` scope;
  - on success sends the identity token string and the **raw** nonce to `signInWithApple`.
  The nonce helper is a pure function and is unit tested. The authorization controller itself only
  runs on a signed build (after merge).
- `AuthModel` (`@Observable`, `@MainActor`) has `state`: `.checking`, `.signedOut`, or
  `.signedIn(Me)`.
  - At launch it is `.checking`. With no token it becomes `.signedOut`. With a token it calls
    `me()`: success means `.signedIn`; `notFound` clears the token and means `.signedOut`; a
    transport error keeps the token and shows a retry.
  - Methods: `sendLink(email:)`, `signIn(pastedLink:)`, `signInWithApple(...)`, `signOut()` and
    `deleteAccount()`. Each maps `APIError` to one plain sentence for the view, as the table below
    says.
- `RootView` shows the screen for the auth state:
  - `.signedOut`: `SignInView`.
  - `.signedIn` with `listener == nil`: a message that this account has no listener yet, and sign
    out.
  - `listener.started == false`: onboarding. In B27a this is a placeholder screen, "Finish setting
    up", with Settings; B27b replaces it.
  - started: the home `TabView`. In B27a it has Settings only; B27b adds tabs.
- `SignInView` has three parts:
  - The Sign in with Apple button (`SignInWithAppleButton`).
  - An email field and "Email me a link". It always says "If that address has an invite, a link is
    on its way" (the server always answers 202).
  - "Paste the link from your email" with a field and "Sign in".
- `SettingsView` shows the account email and three controls:
  - "Sign out".
  - "Link Sign in with Apple", shown when `apple_linked` is false.
  - "Delete account". It needs the word "delete" typed into an alert's field. Then it calls
    `deleteAccount`; on success the state becomes `.signedOut`.

| Error | Sentence shown |
|---|---|
| `unauthorized("invalid_link")` | That link has expired or was already used. Ask for a new one. |
| `unauthorized("invalid_token")` | Sign in with Apple did not work. Try again. |
| `forbidden("not_invited")` | This Apple ID's email has no invite. Join the waitlist at earbrief.peterho.dev, or sign in with your invite's email. |
| `conflict("apple_conflict")` | That Apple ID is linked to a different account. |
| `forbidden("admin")` | The admin account can't be deleted here. |
| `conflict("busy")` | Your episode is being built. Try again in an hour. |
| `rateLimited` | Too many tries. Wait an hour and try again. |
| `transport` | Can't reach earbrief. Check your connection. |
| anything else | Something went wrong. Try again. |

## B27b (outline; detail in its brief)

Onboarding, topics, rules and the episode list.

- **Onboarding** follows the web's steps:
  - topics (`PUT /topics`);
  - your own words, with an optional OPML file through `fileImporter` (read as UTF-8 text) and a
    time zone picker defaulting to `TimeZone.current` (`POST /onboarding/about`);
  - subscribe or listen here, with the feed URL, copy, and the three app links in the formats of
    `onboarding.app_links`;
  - the first-episode state, polled every 10 s for up to 15 minutes while on screen.
- The home tabs are Episodes (the list, read only until B28), Topics, Rules and Settings.
- View models are tested against a fake `EarbriefAPI`.
- Carried from B27a's review: cancelling the Apple sheet shows nothing. A pure
  `AppleSignIn.isCancel(_:)` (true for `ASAuthorizationError.canceled`) is checked before
  `appleFailed()` in both Apple handlers, and unit tested with `.canceled` and `.failed`.
