# EAR-B51 test report

Status: PASS (round 3, after fix round 2; round 1 was FAIL)
Suite: scripts/ios-test.sh, 386 passed, 0 skipped, 0 failed; last line `== ios checks passed`
No Python changed, so scripts/test.sh was not run.

Done when:
- Listed and shown chapters: proven by testListedLeavesOutTheGreetingAndTheSignOff, testShownChapter, testWithNoChapters...
- Widths, point and back: proven by testWidthsFollowLength..., testAPointIsAPlace... and two tester tests over many shapes
- Block tap, one-seek drag: proven by testPressingARealBlockSeeksToItsStart, testADragSeeksOnceOnRelease... The drag test
  drives `ScrubDrag`, not a touch; the gesture's wiring was only read (a real drag is on Peter's checklist)
- One rating pair: proven by testPressingTheRealButtonsRatesTheStoryShown, testRatingIsFor..., testARefusedRating..., testTrafficAndWeather...
- Next disabled: proven by testNextIsDisabledOnTheLastListedChapter; lock-screen tests unchanged and pass
- Download row: save, saving, failure, retry proven by the two download-row tests; download tests unchanged and pass. "Remove" is
  tested through the model; its menu item was only read
- Sheet texts: proven by testSheetTexts, testTheSheetForOneStory, testARecordedStoryWithNoReasons...
- No logging: searched ios/Earbrief for print, Logger, os_log and NSLog; none
- Earlier `missed`: proven by testAMissedDayFromAnEarlierDayIsIgnored
- VoiceOver, 44 points: proven by testTheScreenHasOneRatingPair..., testTheBarHas..., testTheCoverReadsInOrder... (new). Reduce Motion: read
- Pictures: all 36 exist. Bottom on the SE at the largest text: proven by testAFailedDownload... and testBothSentences...; title
  scrolls: proven by testTheTitleKeepsRoomToScroll... (new)
- README updated (read); ios-test.sh passes
Round 1 failure (failed-download sentence cut off at the largest text on the SE): fixed; my test passes as I wrote it.
## Round 2
Tests added to ios/EarbriefTests/TesterB51Tests.swift (2, now 10):
- The title's scroll area on the SE at the largest text: 368 points; 278 with a failed download, 252 with a rating message, 162 with both
- The whole cover at 390x844 and 375x667: labels, reading order, 44-point targets, nothing overlapping in the top row
Top row and status bar: I looked at 5 of the retaken pictures (three phones); margins right, status bar white on ink.
Existing tests: the tracked test diff is two sample-name lists and one added test; nothing weakened.
Notes: no test asserts the status bar's colour (the implementer's report reads as if one does); only the pictures show it. The bar and
the story are separate views, so VoiceOver reading the bar first is for Peter's phone check. Blocks may be 24 wide, as the spec says.

## Round 3
- Blocker (section colour over the text): fixed. Proven by testTheRealSheetLeavesNoSectionColourOverTheTextWhenScrolled (new) on
  the presented sheet, dark, largest text, half scrolled and at the end; I looked at both renders. The implementer's
  testTheSectionColourStaysWithTheHeader also covers the pull-down
- Lost loading state: fixed. Proven by testAReloadShowsASpinnerUntilItLands and testAReloadThatFailsSwapsTheSpinnerForTheSentence (new)
Tests added: those 2, in TesterB51Tests.swift (now 12). Failures: none. Beyond the brief: none
Notes: I did not run either new test against the old code (not mine to change); reading it, both would fail there. Pictures not retaken: they show unscrolled screens.
