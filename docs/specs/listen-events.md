# Spec: the app's listening events and player (EAR-B28)

Decision: `docs/decisions/0018-app-listening-events.md` (what an event means). Built in two parts:
**B28a** (server: table, service, route, tests) and **B28b** (the iOS player, download, event queue
and thumbs). The API's common rules in `docs/specs/api.md` apply throughout.

## B28a: server

### Table `app_listen_events` (migration `0031_app_listen_events`)

| Column | Type | Notes |
|---|---|---|
| `id` | bigserial PK | |
| `listener_id` | int NOT NULL, FK `listeners(id)` ON DELETE CASCADE | |
| `episode_id` | int NOT NULL, FK `episodes(id)` ON DELETE CASCADE | |
| `chapter_index` | smallint NOT NULL, `>= 0` | index in the episode's `segments` list |
| `segment_id` | int NULL, FK `segments(id)` ON DELETE CASCADE | set by the server for story chapters, null otherwise |
| `kind` | text NOT NULL, CHECK in (`start`, `complete`, `skip`, `stop`) | |
| `position_ms` | int NOT NULL, `>= 0` | playhead in the episode |
| `client_event_id` | uuid NOT NULL | made by the app |
| `occurred_at` | timestamptz NOT NULL | the app's clock |
| `received_at` | timestamptz NOT NULL | the server's `now` |

- UNIQUE (`listener_id`, `client_event_id`): de-duplication.
- Index on (`listener_id`, `episode_id`) for B29.
- Match the existing migrations' style and the column types they use for these FKs (if `listeners.id`
  or `episodes.id` is bigint, use bigint). The migration runs on a database that already has rows
  and creates an empty table; downgrade drops it.
- Account deletion (`docs/specs/account-deletion.md` step 5) removes the listener's rows. The
  existing test that finds every table with a `listener_id` must cover it with rows present.

### Service `src/earbrief/listen_events.py`

- `KINDS = ("start", "complete", "skip", "stop")`, `MAX_BATCH = 100`,
  `FUTURE_SLACK = timedelta(minutes=5)`, `MAX_AGE = timedelta(days=30)`.
- `@dataclass(frozen=True) EventIn(client_event_id: UUID, episode_id: int, chapter_index: int,
  kind: str, position_ms: int, occurred_at: datetime)` (aware datetime).
- `@dataclass(frozen=True) IngestResult(accepted: int, duplicates: int, rejected: int)`.
- `ingest(conn, listener_id, events: Sequence[EventIn], *, now) -> IngestResult`:
  1. For each distinct `episode_id`, load its chapters once with `episodes.episode_segments`
     (it raises `NotFound` for a missing, unpublished or another listener's episode).
  2. An event is **rejected** when its episode raised `NotFound`, `chapter_index >= len(chapters)`,
     `occurred_at > now + FUTURE_SLACK`, or `occurred_at < now - MAX_AGE`.
  3. Otherwise insert it with `segment_id` taken from `chapters[chapter_index].segment_id` and
     `received_at = now`, `ON CONFLICT (listener_id, client_event_id) DO NOTHING`. A conflict, or a
     repeat of the same `client_event_id` earlier in the same batch, counts as a **duplicate**.
  4. Returns the three counts; `accepted + duplicates + rejected == len(events)`.
  - A `client_event_id` already used by **another** listener is not a conflict (the key is per
    listener) and leaks nothing.
  - Logs at most one line per call with the three counts and the listener id; never event contents.

### Route

| Route | Body | Success | Errors |
|---|---|---|---|
| `POST /api/v1/listen-events` | `{"events": [{"id": uuid, "episode_id": int, "chapter": int >= 0, "kind": "start"\|"complete"\|"skip"\|"stop", "position_ms": int >= 0, "occurred_at": ISO 8601 with offset}]}`, 1 to 100 events | 200 `{"accepted": int, "duplicates": int, "rejected": int}` | 404 (no bearer or no listener, as every B26b route), 422 (malformed: an unknown kind, a missing field, a naive `occurred_at`, a bool where an int is due, an empty list or more than 100 events), 429 `rate_limited` |

- Same auth and listener dependency as B26b. The rate limit is `accounts.allow` with scope
  `listen_events`, key `listens.keyed_hash(listen_salt, str(user_id))`, limit 60 per
  `SIGNIN_WINDOW` (a constant `LISTEN_EVENTS_LIMIT = 60` beside the others), checked before the
  body is ingested. A 429 is returned, not raised, like `rules`.
- Integers are strict: a JSON `true` or `1.5` is 422 (the `RatingIn` before-validator pattern).
- `docs/api/openapi.json` is regenerated and includes the route, its body and its reply.
- README: a line in the JSON API section.

### Tests (B28a)

Ingestion and every rejection rule; de-duplication within a batch, across two posts of the same
batch, and the same id from two listeners; a second listener's episode and an unpublished one are
rejected with no row written (EI-4); `segment_id` set for story chapters and null for the others;
422 cases; 429 on the 61st batch in an hour; 404 with no bearer; account deletion removes the rows;
the migration on a database with rows.

## B28b: the iOS player

All logic is in plain Swift types tested without AVFoundation playing anything; the views and the
AVFoundation adapter stay thin.

### Client

- `EarbriefAPI.sendListenEvents(_ events: [ListenEvent]) async throws -> ListenEventsReply`
  (`POST /api/v1/listen-events`, authed). `ListenEvent` is `Codable` with the route's field names
  (`id` a lowercase UUID string, `occurred_at` ISO 8601 with offset). The `openapi.json` route test
  covers it.

### `ListenTracker` (pure)

- Built with the episode's chapters (`[(start_s, end_s)]` from `EpisodeDetail.segments`), an
  episode id, an injected clock and an injected UUID maker. It is fed:
  - `played(to position: Double)`: a periodic time update during continuous playback;
  - `seeked(to position: Double)`: a seek, a skip ±15 s, or a chapter jump;
  - `paused(at:)` and `resumed(at:)`; `ended()` (the item played to its end);
  - `closed(at:)`: a new episode replaced this one, or the login ended (EAR-B49). Leaving the player
    screen or going to the background is not a close.
- It returns the events for each input, per decision 0018:
  - entering a chapter while playing → `start` for it;
  - `played` crossing a chapter's end → `complete` for it, then `start` for the next;
  - `seeked` out of the current chapter before its end → `skip` for it (position = where the seek
    began), then `start` for the chapter landed in; a seek within a chapter emits nothing; a seek
    while paused emits nothing (the pause already closed the chapter with `stop`);
  - `paused` → `stop` (position); `resumed` → `start` for the current chapter;
  - `ended` → `complete` for the last chapter; `closed` → `stop` if a chapter is open.
  - A chapter's end is its `end_s`; the last chapter also ends at the item's end.
  - Gaps (found in B28b test round 3): real episodes have a 600 ms silence between chapters
    (`tts.GAP_MS`), longer than the 0.5 s time update. A position at or after a chapter's `end_s`
    and before the next chapter's `start_s` belongs to the **next** chapter, for `played`,
    `seeked` and `resumed`. So crossing into a gap gives `complete` for the
    chapter that ended and `start` for the next, once; the following update inside the next
    chapter gives nothing. Fixtures for the tracker must include gaps. `paused` and `closed`
    always `stop` the chapter that is open, even at a gap position (the player only pauses at a
    position that already went through `played`, so the next chapter is the open one by then).
    The on-screen chapter title (`chapter(at:)`) may still show the earlier chapter during a gap.
- Never two `start`s for a chapter without a `complete`, `skip` or `stop` between them.

### `ListenQueue`

- Persists pending events as JSON in Application Support (`listen-queue.json`, excluded from
  backup), at most 1,000 (oldest dropped first).
- `flush()` sends batches of at most 100, oldest first:
  - 200 → remove the batch (whatever the counts); 422 → remove it;
  - 429, 5xx, `transport` → keep everything and stop until the next trigger;
  - `notFound`/`notSignedIn` → keep nothing: the session is gone (the auth model signs out).
- Flush triggers: enqueue bringing the queue to 20 or more, pause/stop, the app going to the
  background, app launch with a session, and the network becoming reachable (`NWPathMonitor`
  behind a protocol so tests drive it). One flush at a time.
- Sign-out and account deletion clear the queue (and the downloads, below).

### Player and now-playing

- `PlayerModel` owns an `AudioPlayer` protocol (play, pause, seek, rate, current time, duration,
  time updates); `AVPlayerAdapter` implements it. Tests use a fake.
- Opening an episode loads `episode(id:)` and plays the downloaded file if
  there is one, else streams `audio_url`.
- Controls: play/pause, back 15 s, forward 30 s, previous/next chapter, the chapter list (tap to
  jump), a scrubber, and speed 1×/1.25×/1.5×/2×.
- **Background audio:** `UIBackgroundModes: [audio]` in `project.yml`, the session category
  `.playback`, interruption and route-change (headphones out → pause) handled.
- **Lock screen and CarPlay-friendly controls:** `MPNowPlayingInfoCenter` (title, chapter title as
  artist line, elapsed, duration, rate) and `MPRemoteCommandCenter` (play, pause, toggle, skip back
  15, skip forward 30, next/previous track = chapters, change playback position). A CarPlay app
  template needs an Apple entitlement: Peter's, in after-merge.
- **Thumbs on now-playing:** on every chapter row that has a `segment_id` (the current one
  included): up and down buttons showing its `rating`, calling `rate(...)`. Optimistic: a failure
  reverts and shows the error sentence, as the rules toggle does.
- **Lifecycle (B28b fix round 1):**
  - (Changed in EAR-B49, decision 0038.) The player closes, and the tracker gets `closed`, only when
    another episode is opened or the session ends. Closing the Now playing screen, switching tabs,
    going to the background and reaching the end of the episode do not close it. Once closed, every
    control does nothing.
  - Opening the episode that is already current shows the same player: no `closed`, no second
    `start`, the same position, playing or paused as it was. If its first load failed, it loads again.
  - The services object holds the current player strongly until it is closed, then lets it go.
  - Ending the session (sign-out, deletion, a 404 at launch) closes the current player first, then
    clears the queue and the downloads. No event made by a closing player outlives the clear.
  - Seeks complete before time updates count. The adapter drops time updates until the latest seek
    has finished; its completion hops to the main actor and never assumes it is on it.
  - The jump guard, in `PlayerModel` (fix round 2). For each time update:
    1. If it is within the continuous-playback limit of `position` (0.5 s × rate + 1 s), accept it
       and forget any remembered drop.
    2. Else, if a drop is remembered and the update is within the limit of that drop, the player
       really is there. Resync: a forward move goes to the tracker as `played(to:)`, a backward one
       as `seeked(to:)`. Accept the update and forget the drop.
    3. Else, drop it and remember it.
    Whenever the model sets `position` itself (seek, play including the restart at the end, pause,
    item ended, close), it forgets the remembered drop.
  - `ListenTracker.played(to:)` handles every chapter end it crosses. The first `complete` and the
    last `start` carry the update's position. Each chapter wholly crossed in between gets `start`
    at its `start_s` and `complete` at its `end_s`.
  - Audio interruptions: pause at the start. At the end, resume only if playback was running before
    and the system says it should. A route change (headphones out) pauses and is never resumed by
    the system: the adapter reports whether a system pause is resumable.
  - Pausing or closing deactivates the audio session and notifies other apps.
  - A stream that fails mid-play moves the player to a failed state with a sentence.
  - The launch flush and the network monitor start only with a session, from the signed-in root,
    never in the unit-test host.
  - `removeAll()` in the download store cancels running downloads. A download that finishes after
    the clear deletes its temporary file and changes nothing.
- **Downloads:** a Download button per episode, `URLSession` download to
  `Application Support/Episodes/<id>.mp3` (excluded from backup), a Remove button, and a state
  (none, downloading with progress, downloaded, failed with a sentence). Sign-out and deletion
  remove every file.
- **Errors:** loading or streaming failures show a sentence from the existing table. Nothing logs
  the audio URL (its signature), a token or event contents (EI-8).

### Tests (B28b)

`ListenTracker` for every rule above (sequences of inputs → exact events, including pause/resume,
seek in and out, chapter jumps, ending, closing, no double start); `ListenQueue` for each reply, the
1,000 cap, persistence across instances, single flight and each trigger; `PlayerModel` with the fake
player (controls, chapter jumps, the now-playing info and remote commands it sets, local file
preferred, thumbs and their revert); downloads with a stub `URLProtocol` (success, failure, remove,
cleared on sign-out); the client method through the stub. Real playback, background, lock screen,
interruptions and offline listening on a device go to `docs/checklists/after-merge.md`.
