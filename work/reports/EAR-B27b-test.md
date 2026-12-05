# EAR-B27b test report (fix round 1)

Status: PASS
Suite: scripts/test.sh, 2253 passed, 0 skipped, 0 failed (27 deselected live tests; worker skipped 0); last line `== all checks passed`.
iOS: scripts/ios-test.sh, 113 passed, 0 skipped, 0 failed (from the xcresult); last line `== ios checks passed`. I made both runs after adding my tests.
Round 0 (101 iOS tests, the same backend suite) was PASS; the Done-when items from that round are unchanged.

Changes (brief "## Changes", spec B27b):
- refresh() returns its sentence, and onboarding shows it: proven. OnboardingTests.testFailedRefreshShowsItsSentence uses a stub closure, and its `finish()` check is weak: the message was already set by the call before it. My tests use the real AuthModel. testRealRefreshReturnsTheSentenceAndKeepsTheState: a transport failure returns the sentence and the state stays the same; a success returns nil. testGoToMyEpisodesOfflineShowsTheSentenceOnTheFirstEpisodeScreen: `finish()` on its own sets the message, which FirstEpisodeView shows, and a later success clears it. testAlreadyStartedOfflineShowsTheSentenceOnTheAboutScreen covers the 409 path.
- Toggle revert finds the rule by id and index: proven by my tests, not by the implementer's. HomeTests.testFailedToggleRevertsTheRightRuleAfterAReload does insert group 2 at index 0 while the PATCH is pending. But the reload puts both rule 0s at `true`, and the old position-based revert also wrote `true`, so the test passes against the code before the fix. My three tests fail against that code:
  - testRevertAfterAReloadDoesNotFlipTheNewGroupAtIndexZero: the reloaded rules are `false`. The old code flipped group 2.
  - testRevertAfterAReloadThatDroppedTheGroupChangesNothing: the old code flipped the wrong group.
  - testRevertAfterAReloadWithAShorterGroupAtIndexZeroDoesNotTrap: the old code went out of range and crashed.
- Polling keeps going after `transport` and stops on other errors: proven by testTransportErrorRetriesOnTheNextTickOtherErrorsStop, which makes 3 calls; the old code stopped after 1. My tests add:
  - testTransportSentenceShowsWhileItKeepsPolling: the spec says the sentence shows while polling continues.
  - testTransportErrorsForeverStillStopAtFifteenMinutes: 91 calls and t=910 s.
  - testANonTransportErrorAfterARetryStops.
- testAnErrorStopsPollingWithASentence now uses `rateLimited` instead of `transport`. The spec requires this change (B27b: a transport error keeps polling), so it is not a weakening. The test still proves that a non-transport error stops polling with its sentence, and the transport test above covers what it used to check.

Tests added:
- ios/EarbriefTests/TesterB27bTests.swift: the class TesterB27bRound1Tests, 9 tests for the three changes above.

Failures: none

Beyond the brief:
- Low (test quality): HomeTests.testFailedToggleRevertsTheRightRuleAfterAReload does not tell the fixed code from the old code (see above). My tests cover the fix. The orchestrator may want its reload data changed so it does.
- Still open from round 0, all Low: prefix(2000) counts grapheme clusters; SubscribeLinks strips the scheme at the last "://"; "Next" after a rejected OPML file. All were accepted in review.
Notes: pytest took 29 min. The test.sh run was moved to the background by the harness, and I read its result when it finished.
