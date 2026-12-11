# EAR-B28b: In-app player part 2: the iOS player, chapters, background and lock-screen controls, downloads, event queue, thumbs

Story: https://www.notion.so/429074d920fe8142ad79dd68ae098342 (EAR-B28, part 2 of 2)
Depends on: EAR-B28a (done, ca0a3ec)

## Goal
A listener can open an episode in the app and listen to it with chapters, in the background and from
the lock screen, online or downloaded, and thumb the current story. As they listen, the app reports
start, complete, skip and stop per chapter to `POST /api/v1/listen-events`, queued while offline.
This is what makes per-segment listening visible to the server (EAR-25).

## Context to read
- `docs/specs/listen-events.md`, section "B28b: the iOS player": **the contract**. Section "B28a"
  describes the route the app calls.
- `docs/decisions/0018-app-listening-events.md`: what each event kind means. The tracker must match
  it exactly.
- `docs/specs/ios-app.md` and `docs/decisions/0017-ios-app.md`: the app's layout, the API client,
  the error-sentence table, `AuthModel`, the rules for logs (EI-8), iOS 17 with no packages.
- `ios/`: the B27 code. Follow its patterns: `EarbriefAPI` with `APIClient`, the fake in
  `ios/EarbriefTests/TestSupport.swift`, the stub `URLProtocol` tests, the openapi route test,
  `RulesModel`'s optimistic toggle with a revert (for the thumbs), `EpisodesView`.
- `docs/api/openapi.json`: the `listen-events` request and reply.
- The `build-governor:heavy-build` skill.

## What to build
- `sendListenEvents(_:)` on `EarbriefAPI`, `APIClient` and the fake, plus the `ListenEvent` and
  `ListenEventsReply` models.
- `ListenTracker`, `ListenQueue` with a reachability protocol, `PlayerModel` with an `AudioPlayer`
  protocol, `AVPlayerAdapter`, the now-playing and remote-command wiring, a download store, and the
  player view opened from the Episodes tab. All of it as the spec says.
- `project.yml`: `UIBackgroundModes: [audio]` (via the Info.plist properties XcodeGen generates).
- Sign-out and account deletion clear the queue and the downloads.
- `ios/README.md` and the README's iOS subsection: one line each on the player.

## Out of scope
- Any server or Python change. If the app seems to need one, stop and report.
- A CarPlay app template or entitlement, AirPlay pickers beyond what AVPlayer gives, sources and
  reasons (B30), a playback-speed preference saved across launches.
- Any Swift package or other dependency.

## Done when
- [ ] `ListenTracker` is tested with input sequences, comparing the exact list of events (kind,
      chapter, position) each time. Cases:
      - play through two chapters gives `start 0`, `complete 0`, `start 1`;
      - pause then resume gives `stop`, then `start` for the same chapter;
      - a seek within a chapter gives nothing;
      - a seek or chapter jump out of a chapter gives `skip` at the seek's origin, then `start` for
        the chapter it lands in;
      - a seek while paused gives `skip` only when a `start` is open;
      - `ended` gives `complete` for the last chapter;
      - `closed` gives `stop` only when a chapter is open;
      - never two `start`s for one chapter without a closing event between them;
      - every event has a UUID from the injected maker and a time from the injected clock.
- [ ] `ListenQueue` is tested against the fake API:
      - 200 and 422 remove the batch; 429, 5xx and `transport` keep it;
      - `notFound` and `notSignedIn` clear it;
      - batches are at most 100, sent oldest first;
      - the cap is 1,000, dropping the oldest;
      - a new instance on the same file sees the persisted events;
      - only one flush runs at a time;
      - every trigger in the spec starts a flush.
- [ ] `PlayerModel` is tested with a fake `AudioPlayer`:
      - play/pause, back 15 s, forward 30 s, previous/next chapter, a chapter tap, the scrubber and
        the speeds;
      - a downloaded file is played in preference to `audio_url`;
      - the now-playing info it sets: title, chapter, elapsed, duration, rate;
      - the remote commands it handles;
      - the tracker's events reach the queue.
- [ ] Thumbs are tested:
      - they show only for chapters with a `segment_id`;
      - they show the current rating, and call `rate(...)`;
      - a failure reverts and shows the sentence.
- [ ] Downloads are tested with a stub `URLProtocol`:
      - success writes `Episodes/<id>.mp3`, excluded from backup;
      - a failure shows a sentence;
      - Remove deletes the file;
      - sign-out and deletion remove every file and clear the queue.
- [ ] The client's `sendListenEvents` is tested through the stub: method, path, bearer, the body's
      field names and ISO 8601 times, and the reply. The openapi route test covers it.
- [ ] `project.yml` sets the audio background mode, checked by a test or by the built Info.plist in
      the test report.
- [ ] EI-8: no `print`, `os_log`, `Logger`, `NSLog`, `debugPrint` or `dump` in `ios/`; the audio URL
      and event contents are never logged. Checked by a grep in the test report.
- [ ] `scripts/ios-test.sh` ends `== ios checks passed`.
- [ ] `scripts/test.sh tests/test_api.py` ends `== all checks passed`. That is a narrowed run: no
      Python changes, and CI runs the full suite (Peter, 2026-12-05).
- [ ] `git status` shows no generated files.
- [ ] README and `ios/README.md` updated.

## After merge (Peter)
Add to `docs/checklists/after-merge.md` under "EAR-B27: the iOS app" (the orchestrator does this):
on a phone, check playback, background audio, lock-screen controls, an interruption, headphones out,
offline playback of a download, and that events arrive in `app_listen_events`. CarPlay needs an
entitlement.

## Paid calls
None.

## Invariants
- EI-4: events, ratings and downloads use only this listener's bearer and episodes.
- EI-8: no audio URL (it carries the media signature), token or event contents in any log.
- EI-11: if the server refuses or drops events, playback is unaffected; RSS listeners are unchanged.

## Changes
- 2026-12-05, after implementation (orchestrator), spec updated to match:
  - A seek while paused emits nothing. The pause has already closed the chapter with `stop`, so the
    "skip when a start is open" case cannot happen.
  - Download and Remove sit on the player screen, not on the list rows.
  - Previous chapter restarts the current chapter when more than 3 s in.
- 2026-12-05, fix round 1 after review (CHANGES), from work/reports/EAR-B28b-review.md and the
  tester's "Beyond the brief". Spec "Lifecycle (B28b fix round 1)" holds the contract. Each needs
  a test that fails against the current code where the fake player allows it.
  - Blockers:
    - stale time updates after a seek (the adapter's seek generation and completion, plus the
      `PlayerModel` jump guard);
    - a download finishing after sign-out writes nothing back;
    - sign-out closes the player before clearing, so no event survives (EI-4);
    - a tab switch does not close the player, closing happens only on a pop or a new episode, and
      controls do nothing once closed.
  - Should-fixes:
    - resume after an interruption ends, when the system says so;
    - the launch flush and network monitor start from the signed-in root, never in the test host;
    - a mid-stream failure is observed;
    - the audio session is deactivated with notify-others on pause and close.
  - Kept: thumbs on every story chapter row (spec updated). A 404 from the queue does not sign out
    by itself; the next `me()` does.
- 2026-12-05, fix round 2 (the last) after round-2 review (CHANGES) and the tester's round-2 high
  finding. The contract is in the spec's "Lifecycle" section: the jump-guard steps and
  `played(to:)` across several chapter ends.
  - Blocker: the jump guard resyncs, following the steps in order; the drop is forgotten whenever
    the model sets `position`. Tests:
    - 0.5, then 3, 3.5, 4 ends at 4;
    - a backward pair gives `skip`, then `start`;
    - no resync across a seek;
    - one stale update after a seek is still dropped;
    - `played(to:)` across three chapter ends gives every `complete` and `start`.
  - Should-fixes:
    - `PlayerServices` holds the current player strongly until it is closed; tested by dropping
      the model and calling `closeCurrent()`;
    - a route change pause is not resumable (`onSystemPause(resumable:)`); tested with the fake;
    - the seek completion hops to the main actor, not `assumeIsolated`; checked by reading.
- 2026-12-05, blocked after test round 3. The fix rounds are used up. The only failure left is the
  gap between chapters in `played(to:)`; the spec's `ListenTracker` section now holds the gap rule.
  The code is stashed (`dc2a3bd`).
- 2026-12-06, resumed (Peter allowed a third fix round, for the chapter-gap bug only). Stash
  `dc2a3bd` applied on top of 8b75d77. Fix round 3 scope: `ListenTracker.played(to:)` follows the
  gap rule in `docs/specs/listen-events.md` (`ListenTracker`): a position in the gap between two
  chapters belongs to the next chapter, so `complete` and `start` for a chapter end are emitted once.
  `TesterB28bRound3Tests.testAGapBetweenChaptersCompletesTheChapterOnce` must pass. Nothing else
  changes. Then the full `scripts/ios-test.sh`. The server suite is untouched by this part, except
  README.md and the checklist, so `scripts/test.sh --shard 1/5` (lint and format) is enough on the
  server side.
