# EAR-B51 implementation report
Status: DONE
Summary: New Now playing screen (one story, one rating pair, divided scrubber, transport, download row) and a redesigned
sources-and-why sheet, with the chapter list gone. A missed day from before today no longer shows the missed screen.
Files changed (under ios/):
- Earbrief/Models/PlayingScreen.swift (new): listed/shown chapter, rating, block widths and point-position maths, drag
- Earbrief/Models/{WhyContent,TodayState}.swift, Views/TodayView.swift: sheet texts; earlier `missed` ignored
- Earbrief/Views/{PlayerView,SegmentWhyView,NowPlayingCover}.swift (rewritten), {HomeView,Theme}.swift: the screens
- Earbrief/Player/PlayerModel.swift: `rate` reports whether it saved; `sourcesStory` holds the sheet's story
- Earbrief/Sample/*: `weather` scenario, `why` screen, outlets and server sentences
- EarbriefTests/NowPlayingTests.swift (new), TodayTests.swift, SampleTests.swift; README.md
- ../docs/screens/EAR-B51/ (new): four pairs on three phones, light, dark and largest
Done when:
- Listed and shown chapters; widths and point maps: PlayingRulesTests
- Block tap, one-seek drag: testTappingABlock..., testADragSeeksOnce...; Next: testNextIsDisabledOnTheLastListedChapter
- One rating pair: testRatingIsForTheStoryShown..., testARefusedRating..., testTrafficAndWeather..., testAChosenRating...
- Download row: testTheDownloadRow..., testAFailedDownload...; lock-screen and download tests pass unchanged
- Sheet texts: testSheetTexts, testTheSheetForOneStory. Missed: testAMissedDayFromAnEarlierDayIsIgnored
- Nothing new logs (no print/Logger/os_log/NSLog); VoiceOver and 44 pt: hosted tests; no animation added
- Pictures: docs/screens/EAR-B51; largest text on SE: testAtTheLargestText..., testBothSentences...; README updated
Migrations: none | Paid calls: none | Questions for the orchestrator: none
Tests whose expected result changed: SampleTests (two lists of sample names gain `weather` and `why`). None removed.
Deviations from the spec or drawing:
- Close, day and speed are one row set as the navigation bar's title (keeps the status bar white); sizes fixed
- Title stops growing at accessibility3, the bottom at accessibility2, so the SE keeps the bottom on screen
- "Reported by" and "Backed by" hidden with no outlets; checked sentence and download row follow the spec
- Blocks are 44 high but can be 24 wide (spec); `ready:playing` shows the second story, the mini sample the first
## Fix round 1
- Message and bottom take their height first, the middle scrolls: testBothSentencesLeaveTheBottomWholeOnSmallPhones
- Top row on the 20-point margins with 44x44 targets (testTheBarHasCloseTheDayAndTheSpeed); disabled rating pair is an
  outline with muted words; four picture pairs retaken. 380 passed; no expected result changed
## Fix round 2
- Sheet strip: the section colour is now the header's own background, reaching 1000 points above it, in place of the
  fixed strip. It scrolls away with the header, and a long pull shows no gap (one opened past 60 points before)
- Reload: a spinner labelled "Loading" takes the message line's place; the bottom stays on the SE at the largest text
- testTheSectionColourStaysWithTheHeader and testAReloadShowsASpinnerUntilItLands failed before the fix, pass after
- By eye: simulator renders of the view (not a presented sheet; offset set in code), dark at the largest text and light
  at normal: scrolled, at the end, pulled down. No strip, no gap. Pictures not retaken: unscrolled screens look the same
Tests: scripts/ios-test.sh, 384 passed, 0 skipped, 0 failed; last line `== ios checks passed`
Tests whose expected result changed: none
