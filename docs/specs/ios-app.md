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
  - **Any call signs out on 401 `unauthenticated` (EAR-B26d).** When any `APIClient` call that
    sent a bearer gets 401 with code `unauthenticated`, the client clears the `TokenStore` and
    reports it through one hook (for example an `onUnauthenticated` closure or an
    `AsyncStream`), and `AuthModel` moves to `.signedOut`. The call still throws
    `unauthorized("unauthenticated")` to its caller. Other 401 codes (`invalid_token`,
    `invalid_link`) never sign out. Views show nothing extra: the sign-in screen is the message.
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

## B27b: onboarding, topics, rules, episode list, feed link

The app adds no client methods; it uses the B27a `EarbriefAPI`. Each screen has a `@MainActor
@Observable` view model that takes an `EarbriefAPI` and is unit tested against the fake. Views hold
no logic beyond binding.

### Onboarding (`listener.started == false`)

`OnboardingModel` replaces B27a's placeholder. Its `step` is `.topics`, `.about`, `.subscribe` or
`.firstEpisode`, the web's order. It starts at `.topics`.

- **Topics.** Load `GET /topics` and show each topic's name, description and `region_name`, with
  `chosen` as the starting tick. "Next" calls `PUT /topics` with the ticked keys. With none ticked
  the button is disabled. On 422 `no_topics` show "Pick at least one topic." On success go to
  `.about`.
- **Your own words.** Two text fields, "What do you want to hear about?" and "Anything you don't
  want?" (each at most 2000 characters; the model trims to that). An optional OPML file through
  `fileImporter` (`.xml` and `public.opml` if declared, else `.xml`/`.data`): read as UTF-8 text.
  A file that is not UTF-8 or is over 1,000,000 bytes (the server's `opml.MAX_OPML_BYTES`) is
  rejected in the app with "That file can't be read. Export your podcasts as OPML and try again."
  A time-zone picker defaulting to `TimeZone.current.identifier`. "Next" calls
  `onboardingAbout(...)`. Replies:
  - 201: keep `feed_url` (may be null) and go to `.subscribe`.
  - 409 `already_started`: call `AuthModel.refresh()` (re-read `me()`), which shows home.
  - 409 `topics_needed`: back to `.topics` with "Pick at least one topic."
  - 422 `time_zone`: "Pick your time zone from the list."
  - 422 `opml`: "That file can't be read. Export your podcasts as OPML and try again."
  - other 422: "That's too long. Shorten it and try again."
  - otherwise the B27a error table.
- **Subscribe or listen here.** With a `feed_url`: show it, a "Copy" button (`UIPasteboard`), and
  the three app links from a pure `SubscribeLinks.make(feedURL:) -> [(name, URL)]`. Its formats
  match `onboarding.app_links` exactly (Apple Podcasts `podcast://` + URL without scheme; Overcast
  `overcast://x-callback-url/add?url=` + the URL percent-encoded with no safe characters; Pocket
  Casts `pktc://subscribe/` + URL without scheme), tested with the same vectors as the Python
  tests. Say once that the link is shown only now and a new one can be made in Settings. With
  `feed_url` null: "Your episodes will appear in the Episodes tab." Either way, "Done" goes to
  `.firstEpisode`.
- **First episode.** `FirstEpisodeModel` calls `firstEpisode()` and shows `message` as the server
  sends it. While `state` is `queued` or `running` it polls every 10 s, for at most 15 minutes,
  and only while the screen is shown (start on appear, cancel on disappear). Other states stop
  polling. A `transport` error keeps polling on the next tick (within the 15 minutes) and shows
  the transport sentence meanwhile; any other error stops polling and shows its sentence. The
  sleep and clock are injected so tests run instantly. "Go to my episodes" calls
  `AuthModel.refresh()`, which shows home now that the listener has started.

- **Refresh failures.** `AuthModel.refresh()` returns the failure sentence (`String?`, nil on
  success). Wherever onboarding calls it (409 `already_started`, "Go to my episodes") the
  sentence is shown on that screen.

### Home (`listener.started == true`)

A `TabView` with Episodes, Topics, Rules and Settings.

- **Episodes.** `GET /episodes`, newest first as served: title and date per row. Pull to refresh.
  Empty: "No episodes yet. Your first one will appear here when it’s ready." Rows do not open anything until
  B28.
- **Topics.** The same list as onboarding's topics, with "Save" (`PUT /topics`). On success show
  "Saved." On 422 `no_topics` "Pick at least one topic."
- **Rules.** `GET /rules`: groups newest first, each with its text and its rules, each rule with a
  toggle (`PATCH`, optimistic; on failure find the rule again by `preference_id` and `index`, revert it if it is still there, and show the error sentence). A field and "Add"
  (`POST /rules`). Replies: `saved` "Added N rules." (`rule_count`), `no-rules` "No rules found in
  that. Try saying what to skip or prefer.", `unparsed` "Saved. It will be read again later.";
  422 `empty` "Type a rule first.", 422 `too_long` "That's too long. Shorten it and try again.",
  429 the table's sentence. After an add, reload.
- **Settings.** B27a's settings plus "New feed link" (`POST /me/feed-link`): confirm first ("Your
  old link keeps working for 7 days"), then show the URL with Copy and the three app links. A 404
  means the feed is off: "This server doesn't serve a feed. Listen in the Episodes tab."

### Carried from B27a's review

Cancelling the Apple sheet shows nothing. A pure `AppleSignIn.isCancel(_:)` (true for
`ASAuthorizationError.canceled`) is checked before `appleFailed()` in both Apple handlers, and unit
tested with `.canceled` and `.failed`.

## Delivery times (EAR-B56)

The app must not write a delivery time of its own: no "6am", "tomorrow morning" or "due in the morning", whatever a design picture
shows. To say when an episode comes, show the server's sentence as it is: `listener.delivery` from `GET /api/v1/me`, or the
first-episode `message`. If it is missing, say nothing about time. The words live in `docs/specs/delivery-words.md`.
