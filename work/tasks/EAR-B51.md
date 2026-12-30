# EAR-B51: iPhone: Now playing, and sources and why

Story: https://app.notion.com/p/440074d920fe81389ec1d6cff6c34260
Depends on: EAR-B49 (done, 913c315)

## Goal
The full-screen player and the sources sheet match the design: a scrubber divided by story, one rating pair for the story playing, and the
sources one tap away, with the lock screen and downloads working as before.

## Context to read
- `docs/specs/ios-app.md`, "Now playing, and sources and why (EAR-B51)": the contract. Also "The redesign's shell" and "Today's state" under "Today and Earlier".
- `docs/decisions/0040-iphone-now-playing.md`; also 0017, 0018, 0020, 0038.
- `docs/specs/listen-events.md`, "B28b" (what seeking sends); `docs/specs/segment-why.md`; `docs/specs/delivery-words.md`.
- `docs/design/redesign/screens/AppPlaying.png`, `AppWhy.png`, and the `.dc.html` of the same names for sizes. Match, do not copy code.
- `ios/Earbrief/Views/{NowPlayingCover,PlayerView,SegmentWhyView,HomeView,Theme}.swift`, `Models/{WhyContent,TodayState}.swift`, `Player/{PlayerModel,PlayerServices,DownloadStore}.swift`,
  `Sample/`. `ios/README.md`. Tests: PlayerTests, WhyTests, TesterB28b*, TesterB30bTests, TesterB49Tests, TodayTests.

## What to build
1. **Now playing** as the spec says. Put in pure functions: the listed chapters, the shown chapter, block widths, the position for a point on the scrubber and the reverse. Keep `PlayerModel`'s
   seek, jump, remote commands and tracker as they are; `rate` may gain what the "Saved for" announcement needs. A drag calls `seek` once.
2. **The sheet** as the spec says, reusing `WhyContent`.
3. **Sample screens:** a `why` screen; sample data with two outlets on one story, a story with one outlet and no link, and a scenario with a traffic and weather chapter showing.
4. **Carried from EAR-B50's review:** `TodayState` uses `missed` only when it is today or later in the listener's zone (a case with an earlier day in `TodayTests`), and `TodayView` takes the date `.missed`
   carries. The sample `delivery` and first-episode sentences become ones the server really sends (`src/earbrief/delivery.py`, `jobs.py`; "arrives by 6am Eastern" is not one).
5. Pictures in `docs/screens/EAR-B51/` with `scripts/ios-screens.sh`, one or two pairs a call: `ready:playing`, `ready:why`, `no-sections:playing` and the weather scenario's `playing`. Look at each one beside
   the drawing and fix what differs before you report.

Tests that pin the removed chapter list, old wording or old layout may change to the new behaviour; name each in the report. No other test is weakened or removed.

## Out of scope
Clearing a rating, any server or API change, new lock-screen commands, the mini player's look, the tabs, B52's and B53's screens, EAR-B50b, new packages.

## Done when
- [ ] Listed and shown chapters are right for the greeting, a gap, traffic and weather, the sign-off and an episode with no chapters, by tests.
- [ ] Block widths follow length, keep the minimum when it fits and always fill the bar; a point maps to a position and back, 0 and the end included, by tests.
- [ ] A tap on a block goes to that chapter's start. A drag makes one seek and, while playing, no listen events but those of that one seek, by tests.
- [ ] There is one rating pair. It rates the story shown when pressed; a failure restores the old value and shows the sentence; it is disabled on traffic and weather, by tests.
- [ ] Next is disabled on the last listed chapter; the lock-screen tests pass unchanged.
- [ ] Save, progress, remove, failure and retry are all reachable from the download row; the download tests pass unchanged.
- [ ] The sheet's texts for one, two and eleven outlets, a differing source count, no link, a non-http link, no reasons and not recorded, by tests.
- [ ] Nothing new logs a URL, a title or a token.
- [ ] A saved `missed` from an earlier day no longer shows the missed screen, by a test.
- [ ] VoiceOver labels, traits and order as the spec says; every target at least 44 points; no movement with Reduce Motion.
- [ ] Pictures exist for the four pairs. At the largest text the title can be read by scrolling and the bottom controls stay on screen on the SE.
- [ ] `ios/README.md` updated: the player and the new sample names.
- [ ] `scripts/ios-test.sh` ends with `== ios checks passed`. (`scripts/test.sh` is not needed unless a Python file changes.)

## After merge (Peter)
Lock-screen controls, a download and a drag on a real phone, and VoiceOver: `docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
- EI-2: the "checked" sentence appears for stories only and claims no more than grounding does.
- EI-4: everything shown comes from the listener's own episode reply; a cover open when the login ends goes with it.
- EI-8: no logging of `audio_url`, tokens or listen events.
