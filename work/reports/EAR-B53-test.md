# EAR-B53 test report

Status: PASS
Suite: `caffeinate -i scripts/ios-test.sh` (full), 470 passed, 0 skipped, 0 failed; last line `== ios checks passed`. No Python changed, so `scripts/test.sh` was not run.

Done when:
- Screens match, pictures exist: checked by eye, no test. All 63 pictures are there (7 screens, 3 phones, 3 looks). I compared a sample of every screen (17e and SE; not Pro Max) with the drawings; differences are the spec's wording, "Sign out"/"Back", and the API's topics.
- Apple's button and nonce: `SignInWithAppleButton` in `SignInView`; `AppleSignInTests` and `AppleSignIn.swift` unchanged; new `testApplesRequestCarriesTheHashOfTheNonceKept`
- "I have a link", asking for a link: `SignInTests` (state, sentence); new `testIHaveALinkMovesTheFocusToThePasteField` (real field)
- No invite, no listener: `testNoInviteFromAppleShowsItsScreenAndTheWayBack`, `testTheWaitlistIsOnTheServer`, `testAskingForALinkOpensThePasteFieldWithTheSentence`, `HomeTests.testRoutes`; new `testUseMyInvitesEmailMovesTheFocusToTheEmailField`, `testNoPodcastSaysWhoIsSignedInAndBothButtonsWork`
- Step 1: `testTheButtonSaysHowManyAreTicked`, `testContinueSavesOnceInTheServersOrderHoweverOftenTapped`
- Step 2: `testStartsOnInThisAppAndSendsTheWordsAndZoneOnly`, `testMakeSendsOnceHoweverOftenTapped`, `testEveryRefusal`, `testAlreadyStartedReadsMeAndDoesNotSendAgain`, `testALateReplyAfterTheLoginEndedChangesNothing` (EI-4), `testGMTIsNotAZoneSignUpOffers`
- Connect: `testEachOtherChoiceReachesConnectWithItsOwnLink`, `testANullFeedURLStillReachesConnectWithNothingToCopy` (EI-11); new `testWithNoPrivateLinkTheConnectScreenSaysSo`
- VoiceOver, targets, largest text on the SE: new `TesterB53ScreenTests`. With the keyboard up: driven by hand-written UI probe, below; no repo test.
- Words and logging (EI-8): `TesterB52LoggingTests` (no log calls in the app); banned words by grep of the new screens; the link is held only in the model, by reading.
- README updated: read.

Keyboard over "Sign in": a person can still submit. I drove the real app with a throwaway UI test and the software keyboard, on the SE and 17e, at default and largest text:
- Scrolling: one drag brings "Sign in" above the keyboard, which stays up, and tapping it signs in. 12 of 12 (from the field, above it, and the margin).
- Return: does not submit. It closes the keyboard; "Sign in" is then in view and works. 4 of 4.
- The button does not move into view by itself, and drags starting right by the text cursor did not scroll (SE). The email field passed both ways on the SE.

Coverage of rewritten, renamed or removed tests: none lost that still applies. The file checks are in `MixTests.testAFileTheAppRefusesIsNotSent` and `TesterB27bTests`; the old sign-up file sentence went with the file step.

Tests added:
- `ios/EarbriefTests/TesterB53Tests.swift` (10): labels, selected traits, 44-point targets, focus, reach at the largest text, no-podcast screen, null link, nonce, a link the server refuses

Failures: none

Beyond the brief:
- Low: Return in the paste field could submit, or the page could scroll to "Sign in"; today it takes an extra step.
- Cosmetic: a long pasted link wraps to three lines tight against the box's top and bottom edges.
- Low (sample only): `sign-in-link` runs the launch check twice at once; in a hosted window the later one closed the paste field. A real launch runs it once.
Notes: `SignInTests.testOtherFailuresStayOnSignInAndAreAnnounced` pastes a link the app itself refuses, so its `invalid_link` reply is never used; my new test covers that. `simctl` text size on EAR-loop SE and 17e was reset to large; both are shut down.
