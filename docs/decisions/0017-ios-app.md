# 0017: The iOS app: where it lives, minimum iOS, how it is built and tested

Date: 2026-12-05. Story: EAR-B27 (built in two parts, B27a and B27b), then B28 and B30. Spec:
`docs/specs/ios-app.md`.

## Context

Peter decided (2026-12-04) that the app lives in `ios/` in this repo, is an XcodeGen project in
SwiftUI, and is tested with `scripts/ios-test.sh` on a simulator. CI gets no iOS job, because macOS
runners cost money. Signing, the Sign in with Apple capability, real devices and TestFlight are
Peter's, after merge. All logic stays server-side behind `/api/v1` (decision 0016).

## Decision

- **Minimum iOS 17.0.**
  - It gives the Observation framework (`@Observable`), `NavigationStack`, and the SwiftUI APIs the
    app needs without availability checks. It runs on every iPhone from the XS/XR (2018) on.
  - iOS 18 would add little the app needs and drop those phones.
  - The simulator runtime here is iOS 26.5. The tests build against that SDK, with the deployment
    target set to 17.0.
- **No third-party Swift packages.**
  - Networking is `URLSession`, JSON is `Codable`, and the token goes in the Keychain through the
    Security framework. Sign in with Apple is `AuthenticationServices`.
  - A package would be a new dependency, which is Peter's call.
- **The generated `.xcodeproj` is not committed.** `project.yml` is the source, and
  `scripts/ios-test.sh` runs `xcodegen generate` first. `ios/*.xcodeproj` and `ios/build/` are
  git-ignored. This avoids merge noise in a file nobody edits by hand.
- **Bundle id `dev.peterho.earbrief`** (placeholder, for Peter to confirm when he signs it, at which
  point `APPLE_BUNDLE_ID` is set to the same value). `DEVELOPMENT_TEAM` is left empty, and the test
  build passes `CODE_SIGNING_ALLOWED=NO`.
- **The API base URL** comes from the `EarbriefAPIBaseURL` Info.plist key. It is set from the
  build setting `EARBRIEF_API_BASE_URL`, which defaults to `https://earbrief.peterho.dev`. A Debug
  build may override it in a git-ignored `ios/Local.xcconfig`, for example
  `http://localhost:8000`. App Transport Security allows plain HTTP only for `localhost`.
- **The API client is hand-written** against `docs/api/openapi.json`, with no code generator (that
  would be a dependency).
  - The JSON schema is copied into the test bundle at build time.
  - A unit test checks that every path and method the client calls exists in it, so a server change
    that breaks the app fails the iOS tests.
- **Tests:** XCTest unit tests only, no UI tests.
  - Network calls go through a stub `URLProtocol`.
  - View models are tested against a fake client.
  - `scripts/ios-test.sh` picks the first available iPhone simulator.
- **ios/ is in `.dockerignore`**, so the server image never sees it.

## Options considered

- A separate `~/Repos/earbrief-ios` repo. Rejected by Peter: one repo keeps the API schema and the
  client in step.
- iOS 16. It has no `@Observable`, which would mean `ObservableObject` boilerplate everywhere for a
  small gain in reach.
- Committing the `.xcodeproj`. Rejected because of churn; XcodeGen is installed here and in Peter's
  setup.

## Revisit if

Peter wants an iOS CI job, a package (for example a JWT or keychain library) earns its place, or
the minimum version blocks a B28 feature (CarPlay audio and background playback work on 17).
