# EAR-B49: iPhone: theme, three tabs and a player that keeps playing

Story: https://app.notion.com/p/440074d920fe81fb8a15f021f58b1d1e
Depends on: none

## Goal
The iPhone app gets the redesign's shell: one theme, three tabs, and one app-wide player that keeps playing when its screen closes,
with a mini player above the tab bar. EAR-B50 to B53 fill the screens on top of it.

## Context to read
- `docs/specs/ios-app.md`, "The redesign's shell (EAR-B49)": the contract. Also "Home" and "Delivery times".
- `docs/specs/listen-events.md`, "B28b", above all "Lifecycle": when a session ends has changed.
- `docs/decisions/0038-iphone-shell-and-player.md`, and 0017, 0018, 0020, 0030.
- `docs/design/redesign/README.md`; `screens/AppToday.png`, `screens/AppMix.png` (tab bar and mini player); `AppMix.dc.html` for exact sizes.
- `src/earbrief/web/static/earbrief.css`, the two `:root` blocks: the token values.
- `ios/Earbrief/App/`, `ios/Earbrief/Player/PlayerServices.swift`, `PlayerModel.swift`, `ios/Earbrief/Views/`.
- `ios/README.md` and `README.md` where it describes the app: update both.

## What to build
1. **Theme and font** as the spec says. Take the variable TTF and its `OFL.txt` from the `ofl/schibstedgrotesk` folder of
   https://github.com/google/fonts. If the download is refused, do not work around it: use the system font behind the same tokens and say so
   in the report. Check that weights 400, 600, 700 and 800 really render differently.
2. **Tabs, our tab bar, the mini player and the Now playing cover** as the spec says.
3. **The app-wide player** in `PlayerServices`. `HomeView` no longer closes the player on a pop. Remove `activate` if nothing needs it.
4. **What the tabs hold until the later stories,** using today's view models and behaviour, with theme fonts and colours but no redesign:
   - Today: the newest episode's title and a Play button that opens it; the empty and error sentences as in `EpisodesModel`.
   - Earlier: today's episode list; a row opens the episode.
   - Your mix: links to the topics screen, the screen now called Rules (call it "In your own words") and Settings. Every function
     reachable today stays reachable.
   - Now playing: today's `PlayerView` content in the cover, with a close button.
5. **Sample screens** and `scripts/ios-screens.sh` as the spec says. First scenarios: `ready` (three or more episodes, every section colour
   among the stories, one story with no section, one long title) and `empty`. Screens: `today`, `earlier`, `mix`, `playing`, and `mini`
   (an episode playing with Now playing closed, on Your mix). Use invented headlines and `example.com` links. Structure it so later
   stories add a scenario or screen in one place.

## Out of scope
The designs of Today, Earlier, Now playing, sources and why, Your mix, Settings, sign-in and sign-up (B50 to B53). Any server change. Any package.
A swipe to close Now playing. A close button on the mini player.

## Done when
- [ ] Theme: a test reads the light and dark tokens from `earbrief.css` (as a test resource) and finds the app's equal; section keys map as
      specified, unknown and nil to neutral; the font resolves by name in the test host at the weights used; no file outside the theme names a
      literal colour (`.red`, `.secondary` and hex included), checked by a test or a grep quoted in the report.
- [ ] Listening events, with the fake player and exact event lists: closing Now playing while playing sends nothing and playback goes on;
      changing tab sends nothing; opening another episode sends `stop` for the old, then `start` for the new; opening the current one again
      sends nothing and keeps the position, both playing and paused; reopening after a failed load loads again; sign-out while playing in the
      mini player closes the player and leaves the queue and downloads empty; reaching the end keeps the player and play restarts it.
- [ ] A slow load of episode A that finishes after B was opened never plays, never takes the lock-screen controls and sends nothing.
- [ ] Lock-screen commands reach the current player after Now playing closes, and only that one after a switch.
- [ ] The mini player's visibility and title are a pure, tested rule (hidden while nothing is loaded and while the cover is shown).
- [ ] `Segment.section` decodes present, null and missing; `OpenAPISchemaTests` still passes.
- [ ] Sample code is all inside `#if DEBUG`; a Release build for the simulator succeeds and its binary does not contain the sample's strings
      (quote the command in the report). Without `-sample`, launch is unchanged.
- [ ] VoiceOver: each tab says its name, that it is a tab and whether it is selected; the mini player reads as "Now playing: <title>" with a
      separate Play or Pause button; targets are 44 points or more; animations respect Reduce Motion.
- [ ] At the largest text size on the SE nothing overlaps or is cut off so that a control cannot be used.
- [ ] `scripts/ios-screens.sh EAR-B49 ready:today ready:earlier ready:mix ready:playing ready:mini empty:today` works. Look at the pictures
      yourself and fix what is wrong before reporting.
- [ ] READMEs updated.
- [ ] `scripts/ios-test.sh` ends with `== ios checks passed`. If any Python file or Python-tested file changes, also `scripts/test.sh <paths>`.

Old tests that pin "popping closes the player" change to the new rule; no other test is weakened or removed.

## After merge (Peter)
On a phone: audio carries on through closing Now playing, changing tab and locking; the lock-screen controls work after each. In
`docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
- EI-8: no token, audio URL, event or episode content is logged, sample code included.
- EI-4: nothing of one login survives into the next: player, cover, queue and downloads all go when the session ends.

## Changes

**2026-12-29, answers to the implementer's questions, for fix round 1 (not counted: no test or review has failed yet).**
1. A stream that fails after a good load must be recoverable. Build "A stream that fails after a good load" in `docs/specs/ios-app.md`, "Tabs
   and players". Tests with the fake player: play after a failure fetches again, uses the new URL, resumes at the kept position; the exact
   event list; the fetch failing and then succeeding; the reload finishing after another episode was opened does nothing; reopening
   the current episode after a failure; a downloaded episode uses its file.
2. "Episodes tab" becomes "Today tab" in the onboarding and feed-link sentences (the spec's quotes are updated).
3. Pictures: `scripts/ios-screens.sh` saves each one scaled down to at most 440 pixels wide (`sips` is on every Mac), still readable.
   Scale the existing pictures in `docs/screens/EAR-B49/` the same way rather than taking all 54 again.
