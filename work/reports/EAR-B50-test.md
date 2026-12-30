# EAR-B50 test report (reduced scope, after the split)

Status: PASS (one leftover and two parts proven by reading only; see below)
Suite: `scripts/ios-test.sh`, full, foreground: 347 passed, 0 skipped, 0 failed; last line `== ios checks passed`
`scripts/test.sh` with the six Python files asked for: 240 passed, 0 skipped, 0 failed; last line `== all checks passed`

The removal, compared file by file with commit 7254ff3 (read by its SHA only; the stash stack was not touched):
- Eight files differ outside `work/`: AuthModel, EarbriefApp, RootView, ListenQueue, TodayTests, TesterB50Tests, `ios/README.md`, `docs/specs/ios-app.md`. No Python, script or picture differs.
- The app changes are only the queue's re-read and merge, and "Sign in again". `ListenQueue` reads its file once, with the same code as the last commit.
- Kept and tested: late answers and a send landing after a clear (testAnOldLoginsLateAnswerLeavesTheNextQueue, testASendThatLandsAfterTheQueueIsClearedWritesNothingBack);
  the saved copy never written over (testAnUnreadableCopyIsNotWrittenOverAndIsAddedTo); only "not found" is no token (testOnlyNoSuchItemOrNotATokenIsMissing);
  recovery without a tap (testBecomingActiveOrUnlockedChecksAgainWithoutATap, testBothNoticesTogetherSignInAndClearNothing).
- Six tests removed, exactly those the implementer lists. The count agrees: 352 before, less 6, plus 1 of mine, is 347.
- One removed test also held a check on what stays: a second failed retry clears nothing. Nothing else covered it; restored (below).
- The two edited tests lost only queue and "Sign in again" lines. Their saved-copy halves are intact. Clearing an unreadable queue file is still covered by testTheEndOfALoginDeletesFilesItCannotRead.

Done when: the other items stand as in the earlier rounds, and their tests are present and pass.
- VoiceOver announcement and Reduce Motion: NOT PROVEN by a test, by reading only (unchanged since round 0)

Tests added (TesterB50Tests.swift):
- testARetryThatFailsTooKeepsEverything: two unreadable tries keep the login, download, saved copy and queue, and the retry then signs in
- testTheNextLoginGetsNothingFromFilesThatWereNeverRead: now also checks the unread file is deleted at sign-out

Failures: none

Leftover (harmless, for the orchestrator to decide):
- `AuthModel.onStart` is called at each check but the app no longer sets it; only a test does, to count checks. It was added by this task for the removed queue re-read.
  EAR-B50b would use it again. If it should go now, that is an app change plus one test edit (count `me()` calls instead).

Beyond the brief: the low-severity notes of the last report that concern kept code still stand:
- `TokenStore.save()` ignores a Keychain refusal; a late 401 while the token is unreadable could end the current login;
  a token read by the check but unreadable for the next request gives a plain error; `SavedEpisodes.reload()` does not write its merge at once.
Notes: no read permission stands in for a locked phone; a real one was not tried. One long command output was saved by the tool under ~/.claude; I did not open it and printed it again in parts. No guard refused anything.
