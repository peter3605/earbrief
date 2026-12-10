# EAR-B28b test report

Status: PASS
Suite: scripts/ios-test.sh, 169 passed, 0 skipped, 0 failed (xcresult), last line `== ios checks passed`; scripts/test.sh tests/test_api.py (narrowed, Peter 2026-12-05), 64 passed, 0 skipped, 0 failed, last line `== all checks passed`

Done when:
- Tracker sequences: proven by ListenTrackerTests (exact kind/chapter/ms lists for every listed case; paused seek per the accepted change) and TesterB28bTrackerTests.testStartAndCloseAlwaysPairUpOverRandomSequences (300 seeded sequences: no double start, every close names the open chapter, unique ids)
- Queue: proven by ListenQueueTests (200/422 remove, 429/5xx/transport keep, 404/notSignedIn clear, 100-batches oldest first, 1,000 cap, persistence + backup flag, single flight, every trigger) and TesterB28bQueueClientTests (same statuses through the real APIClient and stub URLProtocol; no-token clears with no request)
- PlayerModel: proven by PlayerModelTests (controls, chapters, scrubber, speeds, local file preferred, now-playing info, remote commands, events to sink and to a real queue)
- Thumbs: proven by testThumbsOnlyForChaptersWithASegmentID, testThumbsShowTheCurrentRatingAndCallRate, testThumbFailureRevertsAndShowsTheSentence
- Downloads: proven by DownloadStoreTests (Episodes/<id>.mp3 excluded from backup, 403 and offline sentences, Remove, sign-out and deletion clear files and queue); TesterB28bSessionTests adds the session-gone-at-launch path
- Client sendListenEvents: proven by ListenEventsClientTests (POST, path, bearer, exact field names, lowercase id, ISO 8601 with fraction and Z, reply, status mapping); OpenAPISchemaTests covers Route.listenEvents
- Audio background mode: proven by BackgroundAudioTests; built Info.plist checked: `plutil -extract UIBackgroundModes` gives `["audio"]`
- EI-8: `grep -rnE '\bprint\(|os_log|\bLogger\b|NSLog|debugPrint|\bdump\(' ios/Earbrief ios/EarbriefTests ios/project.yml` found nothing (rc=1); audioURL is only turned into a URL for AVPlayer and URLSession, never stored or logged
- ios-test.sh: `== ios checks passed`
- test.sh tests/test_api.py: `== all checks passed`
- git status: only source files; ios/Earbrief.xcodeproj and ios/build are ignored
- README and ios/README.md: both updated with the player line

Tests added:
- ios/EarbriefTests/TesterB28bTests.swift: tracker fuzz invariant, jump while paused then resume, full play-through, time update while paused, no-chapter episode; queue over the real client per status, transport, no session, events added during a flush, partial flush persisted; session gone at launch clears queue and downloads, transport at launch keeps them; failing queue leaves playback alone (EI-11); previous in first chapter and negative skip clamp

Failures: none

Beyond the brief:
- Low-medium: `ListenTracker.played(to:)` accepts any later position, including a stale periodic AVPlayer time arriving just after a backward seek. That would emit a false `complete` and `start`. Whether it happens depends on timing on a real device, so the fake player cannot reproduce it. Worth checking on a device or guarding against backward/large jumps.
- Low: a download still running at sign-out finishes after `removeAll()` and writes `<id>.mp3` back.
- Low: `didLaunch()` flushes on every launch, not only "with a session"; with no token the flush gets notSignedIn and clears the queue (harmless). On a 404 the queue clears but nothing tells AuthModel to sign out (the spec's parenthetical).
- Nit: thumbs show on every story chapter row, not only the current chapter on now-playing as the spec words it.

Notes: ios-test.sh runs `-quiet`, so I took the counts from the xcresult. My test file has the same Swift 6 main-actor `dir` warnings as the implementer's tests.

## Round 2

Status: PASS
Suite: scripts/ios-test.sh, 183 passed, 0 skipped, 0 failed (xcresult), last line `== ios checks passed`; scripts/test.sh tests/test_api.py (narrowed), 64 passed, last line `== all checks passed`

Fix round 1 (each test fails against the old code where the fake allows it):
- Stale updates: FixRound1 testStaleUpdateAfterABackwardSeekIsIgnored; mine testJumpGuardLimitIsHalfASecondTimesRatePlusOne (boundary 0.5 x rate + 1, scales with rate, dropped update reaches no tracker). Adapter seek generation: device only.
- Download after sign-out: FixRound1 testADownloadFinishingAfterRemoveAllWritesNothing (blocking stub); mine testADownloadAfterRemoveAllStillWorks.
- Close before clear (EI-4): FixRound1 testClearLocalDataClosesThePlayerFirstSoNoEventSurvives; mine testClearWithAPausedPlayerLeavesNothingQueuedOrOnDisk (also a new queue on the same file is empty).
- Close only on pop or new episode, inert once closed: FixRound1 testControlsDoNothingOnceClosed, testActivatingANewEpisodeClosesThePrevious; mine testEveryControlIsInertOnceClosed (skips, chapters, remote, system resume, thumbs, double close), testActivatingTheSamePlayerAgainDoesNotCloseIt (tab switch re-runs .task). Pop wiring (HomeView onChange of path; no onDisappear close) checked by reading.
- Interruption resume, mid-stream failure: FixRound1 tests; adapter notification and session deactivation: device only.
- Launch flush from the signed-in root: FixRound1 testNothingFlushesUntilTheSessionBegins; mine testSessionFlushesOncePerSessionAndAgainAfterSignIn. EarbriefApp no longer calls didLaunch (grep).
- EI-8 grep: rc=1, nothing found. git status: no generated files (xcodeproj and build ignored).

The five changed PlayerTests: not weakened. The jump guard drops a single big jump, as the spec says, so feeding continuous one-second updates through `advance` is the right input. Every assertion and expected event list is the same as before. Elapsed 10 is correct: now-playing refreshes on a chapter change, which with continuous updates happens at 10, and the pause still checks 12.

Tests added: ios/EarbriefTests/TesterB28bRound2Tests.swift (6 tests above)

Beyond the brief:
- High: the guard compares with the model's own position and never re-syncs. One update past the limit, for example a coalesced periodic callback after a main-thread hang or a background throttle, freezes `position`. After that, every later update is dropped too (fake: 0.5, then 3, 3.5, 4 ... leaves position 0.5). The scrubber freezes, and no complete or start events are sent until a seek. The spec rule itself allows this. Suggest re-syncing after N consistent updates, or relying on the adapter's seek generation. Check on a device after a screen lock.
- Low: `PlayerServices.current` is weak; if the popped view frees the model before onChange runs, no `stop` is sent. Device check.
Notes: same Swift 6 main-actor `dir` warnings as the other test files.

## Round 3

Status: FAIL
Suite: scripts/ios-test.sh (full, no args), 199 passed, 0 skipped, 1 failed (xcresult), last line `== ios checks failed at: xcodebuild test`; scripts/test.sh tests/test_api.py (narrowed), 64 passed, last line `== all checks passed`

Fix round 2 (each has a test that can fail):
- Resync 0.5/3/3.5/4, across a chapter end, backward pair (skip, start): FixRound2 tests compare exact positions and event lists; they fail against a guard that never resyncs.
- No resync across a seek, one stale update after a seek: FixRound2 (guard the new rule; the stale case was also in FixRound1).
- `played(to:)` across three chapter ends: FixRound2 testPlayedToAcrossThreeChapterEnds (exact list with positions).
- Strong `current`: testClosingCurrentWorksAfterTheModelWouldHaveBeenFreed (model out of scope before `closeCurrent()`; fails with a weak reference). Route change: testARouteChangePauseIsNotResumedBySystemResume.
- Seek completion: `Task { @MainActor [weak self] ... }` with a generation check, no assumeIsolated (read).
- Existing tests: the files are untracked, so there is no git baseline to diff against. Read instead: the only `onSystemPause` calls in older tests are `?(true)` (PlayerTests 237, FixRound1 108/121, TesterB28bRound2 61) and the fake's type is `((Bool) -> Void)?`. The surrounding assertions match my round-2 notes. Searching session transcripts for older copies was refused by the permission check; I did not retry.
- `scripts/ios-test.sh`: the only change is `"$@"` on the xcodebuild line. With /bin/bash 3.2 and `set -u`: no args adds nothing (not even an empty string), and args with spaces pass through intact.
- `played(to:)`: a bounded `for c in current..<landed` after `guard landed > current`, so no loop can run forever. The last chapter completes only through `ended()`, and a position past the end is handled. My tests cover both.
- EI-8 grep: rc=1. git status: only xcodeproj and build are ignored.

Tests added: ios/EarbriefTests/TesterB28bRound3Tests.swift (9): gap between chapters; past the end from chapter 0, then `ended`; last chapter and beyond; 500 chapters bounded and paired; played while paused or closed; NaN/infinite updates dropped; resync to the end, then `ended`; resync limit scales with rate; route change, then play, then an interruption that resumes.

Failures:
- testAGapBetweenChaptersCompletesTheChapterOnce in TesterB28bRound3Tests.swift: expected `[start 0, complete 0, start 1]`, got `[start 0, complete 0, start 0, complete 0, start 1]`. Likely cause: in ListenTracker.played(to:), when the position is past the open chapter's end but before the next chapter's start, `chapter(at:)` returns the same chapter, and the `landed <= current` branch emits `complete current` and `start current`. Real episodes have a 600 ms gap between chapters (src/earbrief/tts.py GAP_MS, end = cursor + duration, next start = end + 600), and updates come every 0.5 s. So almost every chapter boundary sends a duplicate complete plus a false start. That breaks the spec rule "played crossing a chapter's end → complete for it, then start for the next" and skews the per-segment completion EAR-25 counts. Fix (non-test code): in the gap, start the next chapter (`current + 1`) rather than `chapter(at:)`, or treat the gap as part of the next chapter. The fixtures have no gaps, which is why the earlier tests missed it.

Beyond the brief: none new.
Notes: the full iOS run took about 55 s of testing. The new file has the same Swift 6 `dir` warnings as the others.
