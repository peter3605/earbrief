# EAR-B49 test report

Status: PASS
Suite: scripts/ios-test.sh, 276 passed, 0 skipped, 0 failed (270 as delivered + 6 added); last line `== ios checks passed`
Also: `scripts/test.sh tests/test_shell_scripts.py`, 10 passed; last line `== all checks passed`

Done when:
- Theme: ThemeTests (CSS tokens light and dark, section keys, font by name with four distinct weights, colour scan of every file)
- Events: AppPlayerTests (cover, tabs in a hosted HomeView, switch, reopen playing/paused, failed load, sign-out); the end's exact list was not pinned, now `testReachingTheEndAndPlayingAgainSendsExactlyThese`
- Slow load: `testASlowLoadOfAReplacedEpisodeDoesNothing`; lock screen: `testLockScreenCommandsReachTheCurrentPlayerOnly`
- Failed stream (Changes 1): six AppPlayerTests, plus mine below. Changes 2: `testFeedOffGivesItsSentence`; the onboarding sentence by reading
- Mini player rule: MiniPlayerStateTests. `Segment.section`: SegmentSectionTests; OpenAPISchemaTests passes
- Sample code: all five files inside `#if DEBUG`. Release build succeeded (command as in the impl report). Byte counts of 8 sample strings and type names over the .app: 0 in Release, all present in Debug. No `-sample` parses to nil: `testArguments`
- VoiceOver and 44 pt: `testVoiceOverIsGivenTheTabsAndTheMiniPlayer` reads the real accessibility tree. Reduce Motion: by reading only (`HomeView`, the one animation)
- Largest text on the SE: pictures of today, earlier, mini and playing looked at; chapter rows, Settings, rules and Topics rendered once at 375 points wide at the largest size with a throwaway test (removed; not on the SE simulator). No control overlaps or is cut off
- `ios-screens.sh EAR-B49 ready:playing`: ran in 4 min 52 s, 9 fresh pictures, all 440 wide and readable (looked at 3); its simulators were shut down after. The other five pairs were not rerun
- READMEs: both updated, match the code

Tests added:
- ios/EarbriefTests/TesterB49Tests.swift: exact events at the end and on replay; a stream that fails while paused, then again after recovery, keeping speed and position; sign-out during the first load and during a reload (EI-4); the real AVPlayerAdapter seeking right after load (local file); the VoiceOver tree and target sizes

Failures: none

Beyond the brief:
- Low: the "In your own words" screen's large title is cut to "In your own..." at the largest text on SE width. It is a title, not a control; EAR-B52 redraws the screen.
Notes:
- The implementer flagged the real AVPlayer seek after a reload. It works on the simulator with a file; a signed stream over the network is still only covered by the after-merge phone check.
- The VoiceOver test turns on the simulator's private automation switch (`_AXSSetAutomationEnabled`), since SwiftUI builds no tree without it; a future Xcode could break that test.
- The nine `ready-playing-*` pictures in docs/screens/EAR-B49/ are now from my run.
