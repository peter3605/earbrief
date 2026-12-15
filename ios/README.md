# Earbrief for iOS

SwiftUI, iOS 17 or later, no third-party packages. Contract: `docs/specs/ios-app.md`; decision:
`docs/decisions/0017-ios-app.md`.

The app signs in, runs onboarding, and has Episodes, Topics, Rules and Settings (including a new
feed link) tabs. Tapping an episode opens the player: chapters, background and lock-screen
controls, downloads for offline listening, thumbs, and per-chapter listening events queued on disk
and sent to `POST /api/v1/listen-events` (`Earbrief/Player/`, spec `docs/specs/listen-events.md`).

## Generate the project

The `.xcodeproj` is not committed. From the repo root:

    cd ios && xcodegen generate && open Earbrief.xcodeproj

## Run the tests

    scripts/ios-test.sh

It generates the project, builds, and runs the unit tests on the first available iPhone simulator
with `CODE_SIGNING_ALLOWED=NO`. The last line is `== ios checks passed`. CI does not run it.

## Point a Debug build at a local server

Create `ios/Local.xcconfig` (git-ignored; Debug includes it if present):

    EARBRIEF_API_BASE_URL = http:/$()/localhost:8000

The `/$()/` is needed because `//` starts a comment in an xcconfig. Plain HTTP is allowed only for
`localhost`. The default is `https://earbrief.peterho.dev`.

## Signing

Not set up here. The bundle id is `dev.peterho.earbrief`, the team is empty, and the Sign in with
Apple capability is in `Earbrief/Earbrief.entitlements`. Peter signs it; see
`docs/checklists/after-merge.md` (EAR-B27).
