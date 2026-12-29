# Earbrief for iOS

SwiftUI, iOS 17 or later, no third-party packages. Contract: `docs/specs/ios-app.md`; decision:
`docs/decisions/0017-ios-app.md`.

The app signs in, runs onboarding, and has three tabs: Today (the newest episode and Play), Earlier
(every episode) and Your mix (Topics, "In your own words" and Settings, including a new feed link).
Opening an episode shows Now playing over the tabs: chapters, background and lock-screen
controls, downloads for offline listening, thumbs, and per-chapter listening events queued on disk
and sent to `POST /api/v1/listen-events` (`Earbrief/Player/`, spec `docs/specs/listen-events.md`).

Closing Now playing or changing tab ends nothing: the player keeps playing, with a mini player above
the tab bar (decision 0038). If a stream fails, the next play fetches the episode again (the signed
audio URL may have expired) and carries on from the same place. Colours, type and spacing come only from `Earbrief/Views/Theme.swift`;
a test compares its colours with the web's `earbrief.css`. The font is Schibsted Grotesk
(`Earbrief/Fonts/`, SIL Open Font License).

## Sample screens

A Debug build launched with `-sample <ready|empty> -screen <today|earlier|mix|playing|mini>` shows
made-up data with no account and no network (`Earbrief/Sample/`, all inside `#if DEBUG`). To save
screenshots of those screens to `docs/screens/<story>/`, on three simulators in light, dark and at
the largest text size (each scaled to at most 440 pixels wide):

    scripts/ios-screens.sh EAR-B49 ready:today ready:playing empty:today

Each scenario and screen pair takes a couple of minutes.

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
