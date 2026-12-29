# EAR-B49 implementation report

Status: DONE
Summary: Theme (web tokens, Schibsted Grotesk), Today/Earlier/Your mix tabs, mini player, Now playing
cover, a player that outlives its screen, Debug-only sample screens and `scripts/ios-screens.sh`.

Files changed (ios/ unless said):
- Earbrief/Views: Theme, TabBar, MiniPlayer, HomeView, TodayView, YourMixView, NowPlayingCover (new); the other views (changed: theme, `PlayerView` takes its model, large-text layouts)
- Earbrief/Player/PlayerServices (changed: owns and opens the current player; `activate` removed); PlayerModel, PlayerPorts, ListenTracker (small)
- Earbrief/Sample (new, `#if DEBUG`); Fonts (new, OFL); API/Models (`Segment.section`); App/RootView, EarbriefApp; project.yml
- EarbriefTests: ShellTests, ThemeTests, SampleTests (new); TestSupport, FixRound1/2, TesterB28bRound2 (adapted)
- scripts/ios-screens.sh (new), docs/screens/EAR-B49/ (54 PNGs, 7.9 MB), README.md, ios/README.md

Done when:
- Theme: ThemeTests (CSS tokens, appearance, section keys, font weights, tabular figures, `testNoFileOutsideTheThemeNamesAColour`)
- Listening events: AppPlayerTests (close cover, tab change in a hosted `HomeView`, other/same episode playing and paused, failed load, sign-out, end); slow load: `testASlowLoadOfAReplacedEpisodeDoesNothing`; lock screen: `testLockScreenCommandsReachTheCurrentPlayerOnly`
- Mini player rule, VoiceOver labels and tab traits: MiniPlayerStateTests (values, not an accessibility-tree test); 44 pt and Reduce Motion by code
- `Segment.section`: SegmentSectionTests; `OpenAPISchemaTests` passes
- Release: `xcodebuild build -configuration Release -destination 'generic/platform=iOS Simulator' -derivedDataPath build/release CODE_SIGNING_ALLOWED=NO` succeeded; `grep -rac` of the .app for "Harbour towns", "Unknown sample", "sample@example", "-sample", "SampleRequest", "NoNetworkProtocol": 0 each
- Largest text on SE and `ios-screens.sh` with the six pairs: run and pictures looked at (run one or two pairs per call; all six take longer than 10 minutes). Fixed: missing large titles, oversized close chevron, chapter words breaking at large sizes
- READMEs: both updated

Tests: see Fix round 1
Migrations: none
Paid calls: none
Tests whose expected result changed: none. Adapted to `open` replacing `activate` (two renamed `...Activating...` to `...Opening...`; one now checks `queue.pending` instead of a recording sink)
Deviations from the brief: tab bar sits below the tabs, not over them, and hides with the keyboard; `HomeView` takes an `AppTabs` (testability); Dynamic Type is capped on tab labels, mini player and transport buttons, and the close chevron is a fixed size
Questions for the orchestrator: both answered; see below

## Fix round 1 (the brief's three answers)

1. A failed stream is now recoverable (`PlayerModel`): play or reopen fetches again, loads the new URL or the file, seeks to the kept position, plays; same tracker. A dead item's time updates are ignored; a pause or headphones-out during the fetch cancels the autoplay.
   Tests (AppPlayerTests): `testPlayAfterAFailedStream...` (new URL, position, exact events), `testAFailedRefetch...`, `testAReloadThatLandsAfterAnother...`, `testReopeningTheCurrentEpisodeAfter...`, `testADownloadedEpisodeReloadsFromItsFile`, `testAPauseDuringTheReload...`
2. "Episodes tab" is now "Today tab" (FeedLinkModel, OnboardingView).
3. `ios-screens.sh` scales each picture to at most 440 px with `sips`; the 54 existing ones scaled the same way (all 440 wide, 7.9 MB to 4.2 MB; looked at one). The changed script was not rerun on the simulators.
READMEs: both updated for 1; ios/README.md for 3.
Tests whose expected result changed: `HomeTests.testFeedOffGivesItsSentence` (the new sentence, brief item 2).
Tests: `scripts/ios-test.sh`, 270 passed, 0 skipped, 0 failed, last line `== ios checks passed`; `scripts/test.sh tests/test_shell_scripts.py`, 10 passed, last line `== all checks passed`
For the after-merge phone check: a real `AVPlayer` seek right after loading the new URL (tests use the fake player).
