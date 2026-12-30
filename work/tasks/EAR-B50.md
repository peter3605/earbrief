# EAR-B50: iPhone: Today and Earlier

Story: https://app.notion.com/p/440074d920fe8106b531c73df1d44dc3
Depends on: EAR-B49 (done, 913c315)

## Goal
The Today and Earlier tabs match the design in every state (new episode, first one being made, offline, missed, older ones), a downloaded episode
plays with no network, and the server tells the app when a day was missed and which section a topic belongs to.

## Context to read
- `docs/specs/ios-app.md`, "Today and Earlier (EAR-B50)": the contract. Also "The redesign's shell" and "Delivery times".
- `docs/decisions/0039-iphone-today-offline-and-missed.md`; also 0017, 0018, 0020, 0036, 0038.
- `docs/specs/api.md`, the `GET /api/v1/episodes` row and the `missed` and `topics[].section` notes under it.
- `docs/specs/listen-events.md`, "B28b": what opening and jumping send. `docs/specs/story-sections.md`. `docs/specs/today-page.md`, "The heading's day".
- `docs/design/redesign/screens/AppToday.png`, `AppMaking.png`, `AppOffline.png`, `AppMissed.png`, `AppEarlier.png`; the same names `.dc.html` for sizes. Match, do not copy
  code. `AppMissed`'s and `AppMaking`'s sentences about time are not used (`docs/specs/delivery-words.md`).
- Python: `src/earbrief/delivery.py` (`missed_listeners`), `src/earbrief/jobs.py` (`morning_runs`), `src/earbrief/web/api.py`, `src/earbrief/episodes.py`, `src/earbrief/sections.py`.
- iOS: `ios/Earbrief/Views/{HomeView,TodayView,EpisodesView,Theme}.swift`, `Models/{EpisodesModel,FirstEpisodeModel}.swift`, `Auth/AuthModel.swift`,
  `Player/{PlayerModel,PlayerServices,DownloadStore,ListenQueue}.swift`, `Sample/`. `ios/README.md`.

## What to build
1. **Server.** `missed` and `topics[].section` as `docs/specs/api.md` says. No migration. Regenerate `docs/api/openapi.json` the way the repo does it.
2. **Client models.** `Episode.stories`, the list's `missed`, `Topic.section`, `ListenerInfo.delivery`: all optional, so replies without them decode.
3. **Saved copy** as the spec says, used by the launch check, Today, Earlier and the player. Extend `Reachability` so the app can also ask whether the phone has a
   network now; keep one monitor.
4. **Today and Earlier** as the spec says. Put the choosing of the state, the day headings, the count line, the week groups and the block heights in pure functions.
   Opening at a story: `PlayerServices.open(episodeID:atStory:)` or similar; it sends one `start`, for that story, not one for the opening chapter first. For the episode that is
   already current it jumps there and plays.
5. **`HomeView`** (from EAR-B49's review): it reads `currentChapter` in its own body, so every time update rebuilds it and two throwaway `EpisodesModel`s. Move the bottom bar into its own
   `View` taking `services` and a `Binding<AppTab>`, and make the models once.
6. **Samples:** scenarios `making`, `offline` (with a downloaded older episode), `offline-empty` (none downloaded), `missed` (downloaded), `missed-empty`, `no-sections`
   (list and details without sections or `stories`). In `ready`, some earlier episodes are on the phone and dates span this week and last. Sample dates are
   fixed, so give the samples a fixed "today" too. Nothing shown may depend on the real date.

## Out of scope
Now playing's design (EAR-B51), Your mix and Settings (B52), sign-in and sign-up (B53). Automatic downloads. A download button on Today or Earlier: it stays in Now
playing. Web pages. A push notification when an episode is ready.

## Done when
- [ ] Python tests for `missed`: flag off with the run finished, still running, never started, listener started after the run, episode published, first-episode job running,
      a listener whose local date differs from New York's; flag on before 07:00, after it, and started after 05:00; another listener's episode or miss never shows
      (EI-4); the query failing gives null and the list still loads. For `topics[].section`: a known topic, one without a section, and an unreadable file.
- [ ] `docs/api/openapi.json` is current and `OpenAPISchemaTests` passes. Decoding tests: each new field present, null and missing.
- [ ] A test per rule of "Today's state", in order, and one per screen's exact words, including counts of 1, 6, 10 and 11, no duration, a heading today, six and seven days ago and in another
      year, and a listener time zone whose date differs from the phone's.
- [ ] The older-episode card shows only with both a file and saved details, and never on the episode or making screens.
- [ ] Offline playback, with the fake player: a downloaded episode opens after a transport failure and after a 5xx from the saved details and plays the file; a 404 does not; one not
      downloaded shows its sentence. The listening events are the same as online.
- [ ] The saved file contains no `audio_url` or `chapters_url` value, token or signature (test reads the bytes). It is gone after sign-out, deletion, a 401 and a launch 404, and a
      reply landing after the clear does not bring it back.
- [ ] Launch: transport failure with a saved `Me` reaches the tabs; without one shows the retry; 401 and 404 sign out in both cases.
- [ ] Coming to the front and the network returning each reload Today once; two triggers together make one request.
- [ ] Tapping a block opens at that story: exact events for a new episode, for the current one playing, and for the current one paused.
- [ ] Making: the server's message is shown as sent; blocks follow the API's topics; `published` reloads the list; polling stops when the tab is left.
- [ ] Earlier: the week groups across a year's end and a Sunday and Monday; the episode on Today is not repeated, and is listed when Today shows missed.
- [ ] No delivery time or day word is written by the app: a test looks for "6am", "tomorrow", "this morning" and "due" in the app's Swift strings outside `Sample/`.
- [ ] VoiceOver: labels as the spec says; strips hidden; each heading a heading; the message announced on change. Targets 44 points or more. Reduce Motion respected.
- [ ] Largest text on the SE: every state scrolls, nothing needed is cut off, the play button and the card's button are reachable.
- [ ] Pictures in `docs/screens/EAR-B50/` from `scripts/ios-screens.sh EAR-B50 <pair> [<pair>]` (one or two pairs a call): `ready:today`, `ready:earlier`, `making:today`, `offline:today`,
      `offline-empty:today`, `missed:today`, `missed-empty:today`, `no-sections:today`, `no-sections:earlier`. Look at them beside the design and fix what differs before reporting.
- [ ] `ios/README.md` and, where it describes the API or app, `README.md` updated.
- [ ] `scripts/ios-test.sh` ends with `== ios checks passed`, and `scripts/test.sh` with the touched Python tests and their neighbours ends with `== all checks passed`.

EAR-B49's placeholder tests for Today and Earlier may change to the new screens. No other test is weakened or removed.

## After merge (Peter)
On a phone: a downloaded episode offline from a cold start, and a real first episode being made. In `docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
- EI-4: `missed` and the saved copy belong to one listener; the saved copy goes when the login ends.
- EI-8: no signed link is written to disk; nothing logs episode content, links or the email.
- EI-11: a failure in `missed` or sections never fails the list, the topics or the feed. The morning run is not touched.

## Changes

### Fix round 1 (from work/reports/EAR-B50-test.md)
Fix the cause in the app, not the tests. `TesterB50Tests.swift` is the tester's; do not change it.
1. **Sign-out undone (EI-4).** After every wait in the launch re-check, a login that has ended or changed discards the reply: no state change, no save. Look for the same shape in the rest of `AuthModel` and in `MakingModel`/`EpisodesModel`.
2. **A download outliving the login (EI-4).** After the wait for a fresh link in `PlayerModel.download()`, check it is still the same login before starting. Check every other wait between a login and a file written to disk.
3. **Extra events.** A story-block tap after a failed stream sends one `start`, at that story, with no `start` or `skip` at the old place.
4. `startStory` is cleared when the load it belonged to fails, unless the retry is for that same tap; the main Play button then starts at the usual place. Add a test.
5. A launch that finds no token clears downloads and the queue as well as the saved copy, exactly as the end of a login does. Add a test. A token that could not be read because the phone is locked is not "no token": it must clear nothing.
6. **Look.** Two-line screen headings sit looser than the drawings (about 51pt a line at 40pt type on the 17e; the drawings have about 1.05 times the size). Tighten them in the shared heading style in Theme, so B49's screens follow too, without clipping at the largest text size. Retake `ready:today` and `making:today` only.
7. The offline text now follows the app's choice in `docs/specs/ios-app.md`; no code change.
If `scripts/ios-test.sh` passes 10 minutes on this busy machine, stop it and say so; do not report a run that did not finish.

### Fix round 2, the last (from the retest, work/reports/EAR-B50-test.md)
1. **Files unreadable while locked.** `SavedEpisodes` and `ListenQueue` tell "unreadable" from "absent". An unreadable file is read again before the first write (and when the login check is retried), and is never written over while it cannot be read; what was recorded meanwhile is added to what the file held. A file that reads but does not decode counts as empty, as now. Clearing at the end of a login still deletes the file whether or not it can be read.
2. **Which Keychain answer means "no token".** Only `errSecItemNotFound`, or data that is not a token, is "missing" and clears anything. Every other error is "could not read": it clears nothing and shows the existing retry. The person must still be able to get out: if the retry keeps failing, a way to sign in again stays on that screen, and taking it ends the old login fully (downloads, queue, saved copy) first. The unsigned test build's -34018 must not make the sample app or the tests unusable: they use their own token store.
3. **Recover without a tap** when the app becomes active or protected data becomes available, if the check stopped on "could not read".
4. **`ListenQueue.flush`:** a late 404 (or any late reply) from an old login's send never clears or changes the next login's queue.
Each has a test. Do not change `TesterB50Tests.swift`. Retake the remaining Today pictures whose headings changed (`offline:today`, `offline-empty:today`, `missed:today`, `missed-empty:today`, `no-sections:today`), one or two pairs a call.

### Reduced scope (split, after fix round 2)
The retest failed only in round 2's own locked-phone additions. Two of them move to **EAR-B50b** and leave this task; the whole tree with them is kept in stash 7254ff3442cf63cba3160ed738d67268a55918b2 ("EAR-B50b blocked").
**Out of B50:**
- `ListenQueue` reading an unreadable file again and merging it (item 1, the queue half). The queue goes back to reading its file once, as on the last commit. Its other fixes stay: a send that lands after a clear writes nothing back, and a late reply from an old login changes nothing (item 4).
- The "Sign in again" button and `signInAgain()` / `offersSignInAgain` (item 2, second half). The retry stays.
**Stays in B50:** everything else, including `SavedEpisodes` never writing over an unreadable file, only "not found" meaning no token, and recovery without a tap.
This is a removal, not a fix round: no new behaviour. The tests that cover only the removed parts go with them into the stash and return with EAR-B50b.
