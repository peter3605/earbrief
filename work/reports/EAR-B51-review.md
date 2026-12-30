# EAR-B51 review report

Verdict: PASS (round 2, code review only; the tester has not yet retested fix round 2, see below)
Summary: The right change, close to the drawings, with the rules in tested pure functions and the player's seek, tracker and
lock-screen code untouched. Both round 1 findings are fixed in the code, and fix round 2 added no new problem that I found.
Read, not run: I did not run the suite or the app in either round.

## Round 1 (CHANGES)
- [Blocker, fixed] SegmentWhyView.swift: the section-colour strip was a fixed background of the ScrollView, so it stayed when the sheet
  scrolled and the body text passed over it, unreadable in dark.
- [Should fix, fixed] PlayerView.swift: with `detail` set, `model.isLoading` was ignored, so a reload after a stream failure showed nothing.
- [Note] PlayingScreen.swift, `ScrubberLayout.x(of:)`: only tests call it. The brief asked for it, so it may stay.
- [Note] PlayerModel.swift, `hasWhy`: only tests call it now that PlayerView checks `segment.why`.
- [Note] NowPlayingCover.swift: the top row is the bar's `.principal` item, though the spec says no bar title. Reported, with a reason.
- Pictures (10 of 36 opened) match the drawings but for the spec's own differences and small ones: speed about 14 points further
  right, a lighter divider in light, an outline for the disabled pair. On the SE at the largest text the pair is reached by scrolling.

## Round 2
Changed since the test report, by file time: PlayerView.swift, SegmentWhyView.swift, NowPlayingTests.swift (and the generated Xcode project).
- Sheet: the colour is now the header's own background, reaching 1000 points above it, so it scrolls away with the header and a pull
  shows no gap. testTheSectionColourStaysWithTheHeader reads pixels scrolled and pulled down; the old strip would fail it.
- Reload: a spinner labelled "Loading" takes the message line's place while `isLoading`, and goes on success or failure (then the
  sentence shows). testAReloadShowsASpinnerUntilItLands holds the reply back and checks the SE at the largest text.
- [Note] Both new tests set the state in code. The scrolled sheet in dark was looked at by the implementer only, in renders of the
  view, not a presented sheet; no picture of it is kept.

Invariants checked: EI-2, EI-3, EI-4, EI-8, EI-10, EI-11: all hold. Round 2 touches views and tests only: no logging, no new call.

For the orchestrator:
- **Fix round 2 has not been retested.** EAR-B51-test.md was written at 23:47:29, before the round 1 review (23:48:50) and the fix
  (23:49 to 23:53). Its "Round 2" covers fix round 1, and its 382 tests lack the two new ones. The only run with the fix is the
  implementer's own (384 passed), and iOS checks are not in CI. Before committing, have the tester run `scripts/ios-test.sh` on this tree,
  confirm 384 or more passed with `== ios checks passed`, judge the two new tests and update its report. A failure reopens this review.
