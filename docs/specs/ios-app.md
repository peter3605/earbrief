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
  `feed_url` null: "Your episodes will appear in the Today tab." Either way, "Done" goes to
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

A `TabView` with Episodes, Topics, Rules and Settings. (EAR-B49 replaces these with Today, Earlier and Your mix; see "The redesign's shell".
What each list or form does with the API below still holds.)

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
  means the feed is off: "This server doesn't serve a feed. Listen in the Today tab."

### Carried from B27a's review

Cancelling the Apple sheet shows nothing. A pure `AppleSignIn.isCancel(_:)` (true for
`ASAuthorizationError.canceled`) is checked before `appleFailed()` in both Apple handlers, and unit
tested with `.canceled` and `.failed`.

## Delivery times (EAR-B56)

The app must not write a delivery time of its own: no "6am", "tomorrow morning" or "due in the morning", whatever a design picture
shows. To say when an episode comes, show the server's sentence as it is: `listener.delivery` from `GET /api/v1/me`, or the
first-episode `message`. If it is missing, say nothing about time. The words live in `docs/specs/delivery-words.md`.

## The redesign's shell (EAR-B49)

Decision 0038. Look: `docs/design/redesign/README.md` and its `App*` pictures. Later stories fill the tabs: B50 Today and Earlier,
B51 Now playing, B52 Your mix and Settings, B53 sign-in and sign-up.

### Theme (`Views/Theme.swift`)

- **Colours by role,** each with a light and a dark value equal to the web token of the same role in
  `src/earbrief/web/static/earbrief.css`: background, surface, panel (`--stage`), text, muted, faint, rule, control, primary and
  on-primary, signal and on-signal, hero and on-hero, player background (`--closing`), player idle, button and muted, danger, on-section.
- **Section colours** by the API's section key (`world`, `business`, `tech`, `science`, `sports`). `politics`, `local`, null and any key the app
  does not know get the neutral one. Text on a section colour is always on-section ink. The same in light and dark.
- **Type** by role (display, title, heading, story, body, label, time...), all in Schibsted Grotesk, all scaling with Dynamic Type
  (`relativeTo:`), headlines 800 with tight tracking, story titles 700, times in tabular figures. If the font is missing, the system font.
- **Spacing**: page margin 20, gap between story blocks 3, corner radii, minimum target 44, button height 56.
- Font file, licence: `ios/Earbrief/Fonts/`. `UIAppFonts` in `project.yml`.

### Tabs and players

- Tabs: Today, Earlier, Your mix, in that order, starting on Today. Each keeps its own navigation while another is shown.
- Our tab bar: surface background, icon over label, selected in text colour and others in faint; selection shows by trait and not only by
  colour. Labels stop growing at a size where all three fit; the large content viewer covers larger ones.
- Mini player: above the tab bar on every tab and every screen pushed in one, whenever an episode is loaded and Now playing is not
  shown. Ink, radius 14, at least 60 high: a bar in the current story's section colour, the current chapter's title on one line, a 40-point signal
  play or pause button in a 44-point target. Tapping the rest opens Now playing. Content scrolls clear of it.
- Now playing: a full-screen cover with a close button; the VoiceOver escape gesture closes it too.
- `PlayerServices` is observable: the current player, whether Now playing is shown, `open(episodeID:)` (makes or reuses the player, shows Now
  playing, starts a new one), `closeCurrent()`. When a session ends the cover goes as well.
- **A stream that fails after a good load** (EAR-B49): the player stays loaded and shows its error sentence. The next play, from the button, the mini
  player or the lock screen, fetches the episode again first, because the signed `audio_url` may have expired, prepares the new URL (or the downloaded
  file), goes to the kept position and plays. The fetch failing leaves the same state with its sentence, and play can be tried again. It is
  the same listen: no `start` or `stop` beyond what a pause and a resume send. Opening the current episode again after such a failure does the same.
- `Segment.section` is an optional `{key, label}`; missing or null decodes as nil.

### Sample screens (Debug only)

- `-sample <scenario>` launches on made-up data: fake API, in-memory token, silent player whose clock moves only while playing,
  temporary directories. `-screen <name>` opens a given screen. Unknown names stop with a clear message.
- `scripts/ios-screens.sh <story id> <scenario>:<screen> ...` builds Debug, then for each pair saves
  `docs/screens/<story id>/<scenario>-<screen>-<device>-<variant>.png`. Devices: its own simulators, `EAR-loop 17e` (390 by 844, the
  pictures' size), `EAR-loop SE` and `EAR-loop Pro Max`, made when missing. Variants: light, dark and the largest accessibility text. It shuts
  down only what it booted.

## Today and Earlier (EAR-B50)

Decision 0039. Look: `AppToday`, `AppMaking`, `AppOffline`, `AppMissed`, `AppEarlier`. No title bar on either tab: the drawn heading is the title.

### What is kept on the phone (`Player/SavedEpisodes.swift` or similar)

- One small store in Application Support, excluded from backup, protected until first unlock: `Me`, the last episode list (with `missed`), and the details of
  the newest episode and of every downloaded one. **`audio_url` and `chapters_url` are written as empty strings** (EI-8).
- Written after each successful load of any of them; a detail that is neither the newest nor downloaded is dropped. A file that cannot be read counts as nothing saved.
- Cleared with the queue and downloads when the login ends, for whatever reason (EI-4). A reply that lands after the clear writes nothing.
- **"On this phone"** means the audio file and the saved details are both there: the episode can be played with no network.
- **Launch:** `me()` failing by transport (or a 5xx) with a token and a saved `Me` signs in with the saved one; the check runs again when the
  network returns or Today reloads, silently. A 401 or 404 still signs out. With nothing saved, the retry screen as today.
- **Player:** when `episode(id:)` fails by transport or 5xx and the episode is on this phone, it opens from the saved details and the file. No other error does this.

### Today's state, a pure function of what was loaded and saved

In this order:
1. **The list failed.** If the newest saved episode is on this phone and its date is today: the episode screen, with "You’re offline. This episode is saved on this phone."
   in place of the count line (without "You’re offline." when the phone has a network). Otherwise the **offline** screen.
2. **`missed` is today or later** in the listener's time zone: the **missed** screen. A saved `missed` from an earlier day is ignored (built in EAR-B51).
3. **There is an episode:** the **episode** screen for the newest, whatever its date (its heading says which day).
4. **None:** the **making** screen.

- The first load shows the saved state when there is one, else a spinner; a reload keeps what is on screen until the answer comes.
- Loads: on appearing, on pull to refresh, when the app comes to the front, when the network returns, and by "Try again". One at a time.
- **Day heading**, as on the web (`today-page.md`): from today back to six days ago "Thursday’s episode", else "Episode for December 3", with the year when it
  differs. "Today" is in the listener's `time_zone`. One helper, used everywhere; no ISO date is shown or read out.

**Episode screen.** Signal background. Heading; "Six stories in 6 minutes" (words to ten, then figures; "One story in 1 minute"; minutes rounded, at least 1; a missing
number leaves its half out); a 76-point round play button, "Play Thursday’s episode". Then a block per story in its section colour, 3-point gaps, title and
`m:ss`, heights shared out by length and never less than the text or 44 points; the page scrolls when they do not fit and they fill the screen when
they do. A block opens Now playing at that story; its label is "<title>, <section>, 1 minute 14 seconds". Stories are the segments with a `segment_id`.
No sections: neutral blocks. Details not loaded yet or failed: heading, count line and play button, with blocks from the list's `stories` (no titles, hidden from VoiceOver).

**Making screen.** Title "Making your first episode" while `state` is `queued` or `running`, else "Your first episode". Under it the server's `message` as sent, announced
when it changes. The chosen topics, in the API's order, as equal blocks in their section colours. The row "Change your mix while you wait" (`Theme.text` fill, `Theme.background` words, so it stands apart from the tab bar in dark mode; Peter, 2026-12-30) ("Change your mix" when nothing is
being made) goes to the Your mix tab. Polls as `FirstEpisodeModel` does; when the state becomes `published` it reloads the list. If the topics fail, no blocks.

**When the token or a file cannot be read** (the phone has not been unlocked since a restart, or the Keychain gives an error). Only "not found", or data that is not a token, means signed out.
Any other Keychain error clears nothing and shows "Something went wrong" with a retry; the check runs again by itself when the app becomes active or protected data becomes available. The saved copy
never writes over a file it could not read. EAR-B50b adds the same for the listen queue, and "Sign in again" after a failed retry, which ends the old login fully first (downloads, queue, saved copy).

**Offline screen.** Panel background. "You’re offline" when the phone has no network, "Can’t reach Earbrief" when it has, "Something went wrong" for any other failure. Text:
"<Day> episode isn’t on this phone yet. Connect to the internet to get it." when a newest episode is known and is not on this phone, else "Connect to the internet to get your episode."; "Try again in a
minute." for the other two. Outlined "Try again" button, 48 points.

**Missed screen.** "No episode today". "Thursday’s episode couldn’t be made. You don’t need to do anything.", then `listener.delivery` as sent when there is one. No other word about time.

**The older-episode card,** on the offline and missed screens only, for the newest episode on this phone: signal, radius 20, day heading, "6 minutes, saved on this phone", section
strip 72 high, ink button "Play Wednesday’s" ("Play" when the heading has no weekday). No such episode, no card.

### Earlier

- Every listed episode except the one Today's episode screen shows, newest first. Heading "Earlier". Groups by weeks starting Monday in the listener's
  zone: "This week" (a heading only VoiceOver finds), "Last week", then "Week of December 7" (with the year when it differs).
- Row, at least 92 high: weekday, "6 minutes", "On this phone" when it is, and under it the section strip, 26 high, split by story length. A row is one button:
  "Sunday, December 20, 6 minutes, on this phone". No `stories`: no strip. The row opens Now playing.
- Empty: "No earlier episodes yet." Offline: the saved list, with the failure sentence above it; a row not on this phone still opens and says what failed.

## Now playing, and sources and why (EAR-B51)

Decision 0040. Look: `AppPlaying`, `AppWhy`. The web's rules for the same panel are in `today-page.md`.

### What is current

- **Listed chapters** are all but the greeting (the first chapter, when it has no `segment_id`) and the sign-off (the last, when it has none). A story has a
  `segment_id`; a listed chapter without one is traffic and weather.
- **Shown chapter:** the listed chapter playing; during the greeting the first listed one, during the sign-off the last. A pure function with tests, gaps included.
- While traffic and weather is shown: its title, no section chip, no link, and the rating pair disabled. Nothing above or below moves.

### The screen, ink in light and dark, status bar legible over it

- **Top row:** close (44); the day heading ("Thursday’s episode", `DayWords`), centred; speed as a menu of `PlayerModel.speeds` showing "1×", VoiceOver "Playback speed, 1 times".
  No navigation bar title.
- **Middle,** centred in the space left, scrolling when it does not fit: section chip (none without a section), the title at 40 points as a heading, the link
  "Sources and why you got this" (only when the chapter has a `why`), then the rating pair.
- **One rating pair,** "More like this" (1) and "Less like this" (-1), 52 high, for the shown story. Chosen is signal with ink, and has the selected trait. Pressing the chosen one does nothing: the API
  has no way to clear a rating. It rates the story shown when it was pressed, even if playback moves on. VoiceOver hears "Saved for <title>." Side by side; stacked at accessibility sizes.
- **Bottom,** always on screen at every text size: scrubber, times, transport, download row.
- **Scrubber:** group "Skip to a story"; a block per listed chapter, 44 high to touch with an 18-point bar, 3-point gaps, widths by length with none under 24 when they fit. The shown one takes its
  section colour, the others the idle colour. Tap: plays from that chapter's start ("Skip to: <title>", the shown one selected). **Drag across it:** any position; the elapsed time follows the finger and the seek happens once, on release. The first block's span starts at 0 and the last one's ends at the
  end. With no chapters: one neutral block, adjustable by VoiceOver in 15-second steps, with the episode's title and no pair.
- **Transport:** previous story, back 15, round signal play or pause (84), forward 30, next story (disabled on the last listed chapter). They call the model's functions as they are; the lock
  screen's commands do not change. Symbols stop growing where the row still fits, with the large content viewer.
- **Download row,** one line of at least 44 points under the transport: "Save to this phone"; "Saving, 40%"; "Saved on this phone", which opens a menu with "Remove from this phone"; a failure's sentence with "Try again".
- **Messages** (rating or stream failure): one line between the middle and the scrubber, white with a warning symbol (danger red is not legible on ink), announced. It is in view at every size.
- **Loading:** a spinner. **The episode fails to load:** the sentence and "Try again" in the middle, with close still there.
- There is no chapter list; the scrubber replaces it.

### Sources and why, a sheet

- Belongs to the story it was opened for, also when playback moves on. Opening an article does not stop playback. Corner radius 24. Follows light and dark, except the header, which is the section's colour with ink text.
- Header: "Done" (44) and the title, a heading. Then, each only when it has something to say:
  - **"Why you got this":** the server's `reasons`, in order, as one paragraph; not recorded: the existing sentence, muted. The app writes no reason of its own.
  - **"Reported by two outlets":** the count of outlets listed, words to ten; "Reported by one outlet". When `independent_sources` is at least 1 and differs from that count, the
    existing "Backed by ..." line under it, so a copied report is not passed off as a second source. Rows at least 60 high; a URL makes the row a link with the
    diagonal arrow and the hint "Opens the article"; without one, plain text. Only http and https, as today.
  - **The checked panel:** "Names and numbers in this story were checked against the reporting it came from before it was voiced." For stories with an outlet only.

## Your mix and Settings (EAR-B52)

Decision 0041. Look: `AppMix`, `AppSettings`. The words are the web's (`docs/specs/your-mix.md`) wherever both say the same thing. This
replaces the Topics, Rules and Settings parts of "Home" above; the API calls are the same plus the two routes below.

### Your mix (the tab)

One scrolling page, no list style and no system title bar, like Today and Earlier: heading "Your mix" with an underlined "Settings" link opposite it (below it
when the text is too large for one line), then "Changes start with your next episode." (the drawing's "tomorrow's" is a time we do not promise).

**Topics.** Every topic from `GET /topics`, in its order, as wrapping chips 46 high: on = `Topic.section`'s colour, on-section ink, a 2-point `Theme.text` border;
off = background, `control` border. No region headings and no descriptions on screen. With Differentiate Without Color on, a chosen chip also has a
tick. VoiceOver: a button with the topic's name, selected or not, the description as hint. A name too long for the row wraps inside its chip.

Topics save as they change; there is no Save button. `TopicsModel` keeps `chosen` (shown) and `saved` (what the server last confirmed):
- A tap changes `chosen` at once and saves the whole list. One request is out at a time. Taps meanwhile only change `chosen`; when the reply lands and
  `chosen` differs from what was sent, it is sent again. The last choice wins.
- A success moves `saved` to what was sent. Nothing is shown for it; VoiceOver hears "Saved." once when no save is left.
- A failure puts `chosen` back to `saved`, drops anything waiting, and shows "That change wasn't saved." plus the usual sentence for the error, under the
  chips, announced. The next tap clears it.
- Turning off the last topic is refused before any request: the chip stays on and "Pick at least one topic." shows.
- A load that lands while a save is out or waiting, or after a tap made since it was asked for, does not touch the choice. A save outlives leaving the tab. After the login has
  ended nothing more is sent.
- Sign-up keeps its one explicit save (B53 draws it). It shares the model, not this behaviour.

**In your own words.** Heading, a field (placeholder "Less celebrity news", VoiceOver label "Say what you want to change", at most 2000 characters, grows with its text)
and an ink "Add", disabled while empty or working (spinner). Under it one flat list, newest first as served: each parsed setting's text and a switch, 64 high, hairline between; off = faint text.
The rule text is `Rule.plain()`: `GET /rules` changes from `describe()` to it, as the web did in B46.
A thing said that gave no settings shows its words in quotes and "We couldn't turn this into a change. Try saying it another way.", with no switch; a sign-up group with none is not shown (its text
holds our own lines). Nothing said: "Nothing yet." The switch behaves as today (at once, back on failure with the sentence).
Replies to Add: `saved` "Added."; `no-rules` and `unparsed` "Saved your words, but we couldn't turn them into a change. Try saying it another way."; `empty`
"Type something first."; too long, 429 and the rest as today. A failure keeps the typed text. No text says "rule", "feed" or "preferences".

Topics and words load and fail separately: one failing shows its own sentence with "Try again" and leaves the other usable. Pull to refresh loads both. Loading shows a spinner in its place.

### Settings (pushed; back says "Your mix"; the tab bar stays)

Heading, then rows 58 high with hairlines and a chevron where they lead somewhere. A value that does not fit goes under its label.

| Row | Value | What it does |
|---|---|---|
| Podcast app | none: the app cannot know which one is used | Pushes "Listen in another app": "Other apps use a private link. Anyone who has it can hear your episodes, so don't share it.", "Make a new link", then today's confirm ("Your old link keeps working for 7 days."), then the three app links, "Copy link" and "This link is shown only now." The link itself stays selectable text. A 404: "Other podcast apps aren't available right now. Listen in the Today tab." |
| Time zone | the last part of the identifier with spaces ("New York") | Pushes a searchable list (`UTC` and those of `TimeZone.knownTimeZoneIdentifiers` that the server takes: Area/City names outside `Etc/` and `US/`; plus the saved one), the current one marked. A tap saves (`PUT /me/time-zone`), puts the reply's zone and `delivery` into the signed-in `Me`, then back. A failure stays, with the sentence, and the old one still marked. Above the list, `listener.delivery` as sent; nothing if missing. |
| Import podcasts you follow | "Importing" while it works | Pushes a screen: "Import the list your podcast app exports (an OPML file). We use the show names and descriptions to shape your mix." and "Choose a file". Then `POST /me/shows`. |
| Email | the address | nothing |
| Sign in with Apple | "Linked" or "Not linked" | Not linked: pushes one line and Apple's own button, then `linkApple`; on success back, and it reads "Linked". Linked: no chevron, no action. |
| Privacy and terms | none | A menu with "Privacy" and "Terms", opening `/privacy` and `/terms` of the API's base URL in the browser. |

Then "Sign out" (outlined, 56) and "Delete account" (danger text, 56), both working as today, the typed "delete" included. Both are disabled while either is out. `AuthModel.message` shows where the action was
taken, is announced, and is cleared when a screen opens, so an old failure never shows on another screen.

Import messages: `added` above 0 "Imported. Your next episode takes them into account."; 0 "There was nothing new to add from that list."; `opml`, or a file the app
refuses itself (`OnboardingModel`'s checks, shared): "That file isn't a podcast list we can read. Nothing was saved."; `no_shows` "We found no podcasts in that file. Nothing was saved."; `unavailable`
"We couldn't read that right now. Nothing was saved. Try again later."; the rest from the error table.

### The two new routes (`docs/specs/api.md`)

`PUT /api/v1/me/time-zone` and `POST /api/v1/me/shows`. An app newer than the server gets 404 from them, which must not end the session: "Something went wrong. Try again."

## Sign-in and sign-up (EAR-B53)

Decision 0042. Look: `AppSignIn`, `AppPickTopics`, `AppPickApp`. This replaces the `SignInView` layout under "Sign-in (B27a)" and "Onboarding" under B27b; the API calls, the errors table and
the nonce flow stay.

### Sign-in

Signal background and on-signal ink in light and dark, status bar legible. Everything scrolls; when it fits, the controls sit at the bottom as drawn. No system title bar.
- Four bars under the status bar, 196 high in all, 3-point gaps, heights 74:50:64:38, in the world, tech, business and sports colours, hidden from VoiceOver. They shrink (to 96 at least) before anything has to scroll.
- "Earbrief" at 56, a heading; "A few minutes of news, made for you each morning."
- Apple's own button, black, 56 high, radius 12.
- "Or use the email you were invited with", the field (white, ink border, 56), "Email me a link" (ink, 56; disabled while empty or working), "I have a link" (underlined, 44), "Earbrief is invite-only for now."
- **"I have a link"** swaps the email label, field and button for "Paste the link from your email", its field with the focus, and "Sign in"; the underlined link then reads "Use my email instead", which swaps back. What was typed in either is kept.
- **"Email me a link"** done: the same paste state opens, with "If that address has an invite, a link is on its way. Copy it from the email and paste it here." above the field, announced. The same words whatever the address.
- A failure's sentence shows above the field, in on-signal ink with a warning symbol (the danger red is too weak on signal), announced, and is cleared by the next action or swap. Buttons are disabled, with a spinner in the one tapped, while a request is out.

### No invite

Shown when Apple's sign-in gets `forbidden("not_invited")`; `AuthModel` holds it apart from `message`. Background and text roles of an ordinary page. Heading "You need an invite". "Earbrief is invite-only for now, and the email on
this Apple ID isn't on the list." "If you were invited at another address, or you hid your email from us, sign in with the email that got the invite." Ink button "Use my invite's email": back to sign-in, the email field
focused. Outlined "Join the waitlist": `/waitlist` of the API's base URL in the browser. The settings screen's Apple linking is not affected.

### No listener

Signed in, `listener == nil`: heading "This account isn't set up yet", "You're signed in as <email>, but there is no podcast for this account. Ask the person who invited you.", "Check again" (`refresh()`) and "Sign out". Failures show their sentence.

### Step 1: topics

`OnboardingModel.step`: `.topics`, `.app`, `.connect`.
- "Step 1 of 2" (muted) with an underlined "Sign out" opposite; heading "What do you want to hear about?"; every topic of `GET /topics` in its order, in two equal columns (one at accessibility sizes), buttons at least 68 high, radius 12, text leading. On and
  off look and read as Your mix's chips. No region headings and no descriptions on screen.
- "Anything more specific?" and a field, placeholder "More about batteries", at most 2000 characters, growing with its text.
- Pinned at the bottom on signal: a strip 22 high of one equal block for each chosen topic, in the API's order and section colours, 3-point gaps (hidden from VoiceOver), and an ink button: "Pick at least one" (disabled), "Continue with 1 topic", "Continue with 3 topics". At
  accessibility sizes the strip goes, and the footer may scroll with the page. The keyboard never hides the field.
- The button saves the topics once (`PUT /topics`) and goes to step 2. A failure stays, with its sentence above the footer, announced. The load failing: its sentence and "Try again".

### Step 2: where to listen

- "Step 2 of 2" with an underlined "Back" opposite (VoiceOver escape and the edge swipe too); going back keeps the topics, words, zone and choice. Heading "Where do you want to listen?".
- One choice of five, rows at least 66 high: "In this app" ("Learns fastest"), "Apple Podcasts", "Overcast", "Pocket Casts", "Another app" ("Copies your link"). The first is chosen at the start. Chosen: the tech section colour, on-section ink, 2-point `Theme.text`
  border; others: background, `control` border. A tick too with Differentiate Without Color. VoiceOver: name, note, selected.
- "Other apps use a private link. Anyone who has it can hear your episodes, so don't share it."
- "Time zone: New York" and an underlined "Change", which opens the zone list of Settings with search, choosing only: no request, and no line about delivery. It starts as the phone's zone, or `UTC` when that is not a name the server takes. The list is B52's filtered one.
- Pinned at the bottom on signal, the ink "Make my episode" (spinner and disabled while working).

"Make my episode" calls `onboardingAbout(want:, dontWant: "", opml: nil, timeZone:)` once, however often it is tapped:
- 201 and "In this app": `AuthModel.refresh()`, which shows Today and its making screen. If the refresh fails, the sentence shows and the button becomes "Go to my episode", which only refreshes: the episode is already started and is not asked for twice.
- 201 and another choice: `.connect`, with the reply's `feed_url`. "Another app" also puts it on the clipboard.
- 409 `already_started`: refresh. 409 `topics_needed`: step 1 with "Pick at least one topic." 422 `time_zone`: "Pick your time zone from the list." Another 422: "That's too long. Shorten it and try again.", on step 1, where the text is. The rest from the
  error table, here. All are announced. A reply after the login ended changes nothing.

### Connect another app

No way back: the episode has been started. Heading "Add Earbrief to Overcast" ("Add Earbrief to your app" for "Another app"). Text: "You're set up. Add your private link now: it is shown only this once. You can make a new one in Settings."
- A named app: ink "Open Overcast" (the link from `SubscribeLinks`) and outlined "Copy link". If it does not open: "Couldn't open Overcast. Copy the link and add it there yourself."
- "Another app": "Your link is copied. Paste it where your app adds a show by its address." and outlined "Copy link again".
- The link itself as selectable text, and "Anyone who has it can hear your episodes, so don't share it." Copying is announced ("Copied.").
- "Go to my episode": `refresh()`. A failure shows its sentence.
- `feed_url` null: heading "Other podcast apps aren't available right now", "You're set up. Listen in the Today tab.", and the same last button.
- The link lives only in the model and goes with it.
