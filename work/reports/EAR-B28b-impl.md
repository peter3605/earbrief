# EAR-B28b implementation report

Status: DONE
Summary: The iOS player: ListenTracker, ListenQueue (disk, single flight, triggers), PlayerModel over
AudioPlayer/NowPlaying/RemoteCommands protocols, AVPlayerAdapter, DownloadStore, PlayerView, thumbs,
`sendListenEvents` client, audio background mode, session-end cleanup. No server change.

Files changed:
- ios/Earbrief/Player/ (new): ListenTracker, ListenQueue, DownloadStore, PlayerModel, PlayerPorts, AVPlayerAdapter (also now-playing and remote commands), PlayerServices
- ios/Earbrief/Views/PlayerView.swift (new); EpisodesView.swift (changed: rows open the player)
- ios/Earbrief/API/Models.swift, APIClient.swift (changed): ListenEvent, ListenEventsReply, Route.listenEvents, sendListenEvents; Episode is Hashable
- ios/Earbrief/Auth/AuthModel.swift (changed): `onSessionEnd` hook, called on sign-out, deletion, session gone
- ios/Earbrief/App/EarbriefApp.swift, RootView.swift (changed): wiring, launch and background flush triggers
- ios/project.yml (changed): UIBackgroundModes audio
- ios/EarbriefTests/: ListenTrackerTests, ListenQueueTests, PlayerTests, PlayerStorageTests (new); TestSupport.swift (FakeAPI episode/rate/listen)
- README.md, ios/README.md (changed): player lines

Done when:
- Tracker sequences: ListenTrackerTests (all listed cases)
- Queue: ListenQueueTests (replies, batches, cap, persistence, single flight, every trigger)
- PlayerModel: PlayerModelTests (controls, local file, now-playing, remote, events reach sink and a real queue)
- Thumbs: testThumbs* (3 tests)
- Downloads: DownloadStoreTests (success and backup flag, failure, remove, sign-out and deletion clear files and queue)
- Client: ListenEventsClientTests; OpenAPISchemaTests covers the new route through Route.allCases
- Audio background mode: BackgroundAudioTests reads the built Info.plist
- EI-8: grep for print/os_log/Logger/NSLog/debugPrint/dump( in ios/Earbrief and ios/EarbriefTests found nothing (rc=1); the audio URL is never stored or logged
- git status: no generated files (xcodeproj and build are ignored)

Tests: scripts/ios-test.sh last line: `== ios checks passed`
Tests: scripts/test.sh tests/test_api.py (narrowed per Peter, 2026-12-05): 64 passed; last line `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief:
- The "seek while paused gives skip only when a start is open" half "open while paused" cannot occur through the tracker's API (pause closes the start); the paused case (nothing) is tested and the open-and-playing case emits skip.
- Download and Remove buttons are in the player screen, not on list rows.
- "Previous chapter" restarts the current chapter when more than 3 s in, else goes to the previous one.
- Minor Swift 6 warnings in tests (main-actor `dir` in setUpWithError).
Questions for the orchestrator: none

## Fix round 1

Status: DONE. All four blockers and four should-fixes from the review are fixed.

Changes (all under ios/):
- Stale time updates: `AVPlayerAdapter.seek` counts seeks, uses the completion handler, and drops `onTime` until the latest seek finishes. `PlayerModel.timeUpdated` ignores an update more than `0.5 x rate + 1` s from `position`, without passing it to the tracker.
- Downloads after clear: `DownloadStore` has a generation counter and a task per download. `removeAll()` bumps it and cancels the tasks. A stale download deletes its temp file and changes nothing.
- Sign-out: `PlayerServices` tracks the current player (`activate`, `closeCurrent`); `clearLocalData()` closes it before clearing the queue and downloads.
- Tab switch: `PlayerView` no longer closes on `onDisappear`. `HomeView` owns the Episodes `NavigationStack` path and closes the current player when the path empties; `activate` closes the previous player when another opens. Every `PlayerModel` control returns early once closed.
- Interruptions: new `onSystemResume` on `AudioPlayer`, fired on interruption `.ended` with `shouldResume`. The model resumes only if the system paused it (`pausedBySystem`).
- Mid-stream failure: the adapter observes `failedToPlayToEndTime` and calls `onFailed`.
- Audio session: deactivated with `.notifyOthersOnDeactivation` on pause and stop, reactivated on play.
- Launch flush and network monitor: removed from `EarbriefApp.init`. `HomeView` `.task` calls `services.sessionBegan(reachability:)`, which starts the monitor once (`ListenQueue.monitor`) and flushes once per session. The test host never reaches it.

Tests: new ios/EarbriefTests/FixRound1Tests.swift (stale update after a backward seek, controls inert once closed, clear closes the player first, a new episode closes the previous, system resume rules, mid-stream failure, no flush before the session begins, download finishing after `removeAll()` with a blocking stub). The adapter's seek and session handling and the view wiring need a device; they are not unit-testable.

Tests whose expected result changed (PlayerTests.swift, the implementer's own, not the tester's file): the jump guard rejects single big jumps, so `testPlayPause`, `testBack15AndForward30`, `testChapterControls`, `testNowPlayingInfo` and `testEventsReachTheQueueThroughTheWholeListen` now feed continuous updates through a new `advance(_:to:)` helper. `testNowPlayingInfo` expects elapsed 10 (refreshed when chapter 1 begins) instead of 12. TesterB28bTests.swift is unchanged and passes. `FakeAudioPlayer` gained `onSystemResume`.

Not done: a 404 from the queue still does not sign out by itself (kept, per the brief). Nothing added to the README or checklist; the existing after-merge interruption line now matches the behaviour.

Final runs:
- scripts/ios-test.sh: `== ios checks passed`
- scripts/test.sh tests/test_api.py: `== all checks passed` (64 passed). An earlier unnarrowed `scripts/test.sh` exceeded the 600 s timeout and was stopped; it is not counted.

## Fix round 2

Status: DONE

Changed:
- PlayerModel.swift: jump guard per the spec steps (accept within the limit and forget any drop; else resync when the update agrees with the remembered drop, forward by `played(to:)`, backward by `seeked(to:)`; else drop and remember). `droppedUpdate` is forgotten in seek, play, pause, itemEnded and close.
- ListenTracker.swift: `played(to:)` completes and starts every chapter end crossed (a bounded `for c in current..<landed`; no unbounded loop). First complete and last start carry the update's position; chapters crossed in between use their own bounds.
- PlayerServices.swift: `current` is strong; `closeCurrent()` closes, then sets it to nil.
- PlayerPorts.swift, AVPlayerAdapter.swift: `onSystemPause(resumable:)` (interruption true, route change false; model sets `pausedBySystem = resumable`). Seek completion is `Task { @MainActor [weak self] in ... }`, no assumeIsolated.
- scripts/ios-test.sh: extra arguments are passed on to `xcodebuild test` ("$@"); with none it behaves as before.
- Existing tests: only `onSystemPause?()` became `onSystemPause?(true)` (and the fake's type) in PlayerTests, FixRound1Tests, TesterB28bRound2Tests. No assertion changed.
- FixRound2Tests.swift (new, 8 tests): resync 0.5/3/3.5/4; resync across a chapter end; backward pair (skip, start); no resync across a seek; stale update after a seek still dropped; tracker across three chapter ends; strong current then `closeCurrent()`; route-change pause not resumed.

The earlier "hang": no code hang. The first two full runs were stopped at the cap while still building and launching (likely machine load); the full iOS suite now takes about 90 s. One of my new tests had a wrong expectation (11 was within the limit of 9.8, so it was accepted); I corrected the test input, not the code.

Against the round-1 code (by reading the diff, no stash): resync, resync across a chapter end, backward pair, tracker across three chapter ends, strong current and route-change tests fail (position freezes, one chapter end handled, weak `current`, resumable pause). The two seek tests pass on the old code too (they guard against the new rule); the stale-update-after-seek case was already covered by FixRound1.

Last lines:
- scripts/ios-test.sh (full, no arguments): `== ios checks passed`
- scripts/test.sh tests/test_api.py (narrowed, 64 passed): `== all checks passed`
