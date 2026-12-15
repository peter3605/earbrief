# EAR-B28b test report (fix round 3: the chapter-gap rule)

Status: PASS
Suite: scripts/ios-test.sh (full, no args), 213 passed, 0 skipped, 0 failed (xcresult), last line `== ios checks passed`; scripts/test.sh --shard 1/5, last line `== all checks passed` (email Worker 15/15)

Done when (fix round 3, brief `## Changes` 2026-12-06):
- `played(to:)` follows the gap rule, one `complete` and one `start` per chapter end: proven by TesterB28bRound3Tests.testAGapBetweenChaptersCompletesTheChapterOnce (failed in round 3, passes now) and the new tests below.
- Gap rule for `resumed`: testResumingInAGapStartsTheNextChapter, testResumingExactlyAtAChapterEndStartsTheNextChapter, testPausedBeforeTheEndThenResumedInTheGapStartsTheNextChapter (stop 0, then start 1, no complete 0).
- Gap rule for `seeked`: testASeekIntoTheGapAfterTheCurrentChapterSkipsItAndStartsTheNext, testASeekWithinTheGapOfTheOpenChapterGivesNothing, testASeekBackIntoAnEarlierGapSkipsAndStartsTheChapterAfterIt, testASeekIntoAGapWhilePausedGivesNothingAndResumeStartsTheNext.
- Pause and resume in a gap: testPauseAndResumeInAGapStopThenStartTheNextChapter (stop 1, start 1, nothing on the next update).
- Several ends with gaps in one update: testPlayedAcrossTwoChapterEndsWithGapsLandingInASecondGap (exact positions, wholly crossed chapter at its own bounds).
- Through PlayerModel with gapped segments: testThePlayerSendsOneCompleteAndOneStartPerGapAtHalfSecondUpdates (updates at 0.3 + 0.5n, so 10.3 and 20.3 land in gaps), testAPlayerSeekIntoAGapSkipsAndStartsTheNextChapter.
- Invariant: testTheOpenChapterFollowsTheGapRuleOverRandomSequences (300 seeded sequences on 5 gapped chapters: while playing, the open chapter after every input equals the chapter the rule gives; no double start; every close names the open chapter).
- Each new resumed/seeked test fails against the round-3 code (it used `chapter(at:)`, which gives the chapter before the gap): checked by reading the old branch logic quoted in the round-3 report.
- No regression: every earlier test (ListenTrackerTests incl. the display-only `chapter(at:)` gap test, PlayerTests, FixRound1/2, Tester rounds 1-3, queue, downloads, client) passes in the full run. EI-8 grep rc=1. git status: only source files (xcodeproj and build ignored).

Tests added:
- ios/EarbriefTests/TesterB28bRound4Tests.swift (13 tests above). One of my own expectations was wrong on the first run (0.5 s steps land exactly on 10.0, the chapter end, not in the gap); I changed the update times to land in the gaps, which is the case the test is for.

Failures: none

Beyond the brief:
- Low: at the tracker level, `paused`/`closed` at a gap position with chapter 0 still open give `stop 0`, although the spec lists `paused` under the gap rule. Not reachable through PlayerModel: the model only pauses at a position that already went through `played(to:)`, which moves the open chapter first. Worth a spec sentence.
- Nit: `chapter(at:)` (display, now-playing artist line, previous-chapter) still puts the gap in the chapter before, so for 0.6 s the UI shows the previous title while events name the next. The implementer flagged this too.

Notes: same Swift 6 main-actor `dir` warnings as the other test files. I ran shard 1/5 a second time by mistake while checking git status; both runs passed.
