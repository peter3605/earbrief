# Earbrief for iOS

SwiftUI, iOS 17 or later, no third-party packages. Contract: `docs/specs/ios-app.md`; decision:
`docs/decisions/0017-ios-app.md`.

The app signs in, runs sign-up, and has three tabs: Today (today's episode, its stories as
colour blocks to play from, or why there is none), Earlier (the other episodes by week) and Your mix
(topic chips that save as they are tapped, "In your own words", and Settings: a private link for
other podcast apps, time zone, importing the podcasts you follow, linking Apple, privacy and terms,
sign out and delete account).
Opening an episode shows Now playing over the tabs (decision 0040): the story being heard with its
one rating pair and "Sources and why you got this", a scrubber divided into one block per story to
tap or drag, the transport, and saving the episode for offline listening. Playback carries on in the
background and from the lock screen, and per-chapter listening events are queued on disk and sent to
`POST /api/v1/listen-events` (`Earbrief/Player/`, spec `docs/specs/listen-events.md`). Which story is
shown and where the blocks sit are in `Earbrief/Models/PlayingScreen.swift`.

Closing Now playing or changing tab ends nothing: the player keeps playing, with a mini player above
the tab bar (decision 0038). If a stream fails, the next play fetches the episode again (the signed
audio URL may have expired) and carries on from the same place. Colours, type and spacing come only from `Earbrief/Views/Theme.swift`;
a test compares its colours with the web's `earbrief.css`. The font is Schibsted Grotesk
(`Earbrief/Fonts/`, SIL Open Font License).

## Sign-in and sign-up (EAR-B53, decision 0042)

Sign-in offers Apple, or a link by email that is pasted back into the app ("I have a link" opens the
paste field). An Apple ID with no invite gets its own screen, with the way back to the email field
and the waitlist page; a signed-in account with no listener gets one that can check again or sign
out. Sign-up is two steps: the topics (with an optional line in your own words), then where to
listen, with the time zone. "In this app" goes straight to Today; each other choice shows the
private link once, to open in that app or copy. The logic is in `Earbrief/Auth/AuthModel.swift` and
`Earbrief/Models/OnboardingModel.swift`.

## Offline (EAR-B50, decision 0039)

The app keeps `saved.json` in Application Support (`Earbrief/Player/SavedEpisodes.swift`): who is
signed in, the episode list, and the details of the newest and the downloaded episodes, without
their signed audio links. With it the app opens with no network and plays a downloaded episode. The
session is checked again at the next load, and the file is deleted whenever the login ends.

Before the first unlock after a restart the files and the Keychain cannot be read. A `saved.json`
that cannot be read is read again later and is never written over until then. Only "no such item"
(or an item that is not a token) means nobody is signed in; any other Keychain error clears nothing,
shows the retry, and checks again when the app becomes active or the phone unlocks.

## Sample screens

A Debug build launched with `-sample <ready|empty|making|offline|offline-empty|missed|missed-empty|no-sections|weather|unsaved|linked>
-screen <today|earlier|mix|playing|mini|why|settings|time-zone|another-app|import|apple|sign-in|
sign-in-link|no-invite|pick-topics|pick-app|connect|no-listener>` shows
made-up data with no account and no network (`Earbrief/Sample/`, all inside `#if DEBUG`). `weather`
is `ready` with a traffic and weather chapter, which `playing` then shows; `why` opens the sources
sheet for one story. `linked` is `ready` with Apple linked (`ready` itself is not). The scenario
`unsaved` is `ready` with a server that refuses a topic change; with
`-screen mix` the sample taps a topic and the screen shows the failure. The last seven screens are
sign-in and sign-up: they use the same made-up data whichever scenario is named. To save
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
