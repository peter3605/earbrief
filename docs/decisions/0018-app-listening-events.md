# 0018: What the app's player reports, and how the server takes it

Date: 2026-12-05. Story: EAR-B28 (built in two parts, B28a server and B28b app), read by EAR-B29.
Spec: `docs/specs/listen-events.md`.

## Context

EAR-25 showed that podcast apps fetch the whole file, so the server cannot see what was played
(DESIGN §8). The app's own player can: it knows when a chapter starts, ends, is skipped, or is
paused. EAR-B28 asks for start, complete, skip and stop per segment, batched and sent when online,
landing in a new `app_listen_events` table with ingestion and de-duplication tested. EAR-B29 then
turns them into learning signals. This decision fixes what an event means, so B28 records it and
B29 can trust it.

## Decision

- **An event is about a chapter, named by its index** in the episode's `segments` list (the same
  list `GET /api/v1/episodes/{id}` returns). The app never sends a `segment_id`; the server derives
  it from the index, so a client cannot attach an event to a segment outside its episode. The open,
  any interlude and the close are chapters too (their `segment_id` is null); B29 can ignore them.
- **Four kinds, defined by the player, not inferred:**
  - `start`: playback is running inside a chapter it was not already in (entering it by playing,
    seeking or resuming after a pause).
  - `complete`: playback ran past the chapter's end without a seek or chapter jump: the listener
    heard it to the end.
  - `skip`: the listener left the chapter before its end by seeking or jumping to another chapter.
  - `stop`: playback paused or ended inside a chapter (pause, the app closing the player, or the
    episode ending inside it). Resuming makes a new `start`.
  Every event carries `position_ms`, the playhead in the episode when it happened.
- **De-duplication is by a client-made UUID**, unique per listener. A retried batch adds nothing.
  The server answers which events it took, which were duplicates and which it refused, so the app can
  drop the whole batch on any 200 and never retry forever.
- **Events the server cannot place are refused one by one, not by failing the batch:** an episode
  that is not this listener's published episode (EI-4: the same answer as missing), a chapter index
  out of range, or an `occurred_at` more than 5 minutes in the future or more than 30 days old. A
  malformed body is 422 and the app drops it too.
- **Rate limit:** 60 batches an hour per user (scope `listen_events`), of at most 100 events each.
  That is far above one listener's use and bounds a broken or hostile client.
- **Nothing identifying the device is stored**: no IP, user agent or device id (EI-8). The table is
  keyed by listener and episode and is deleted with the account.
- **No setting.** The route exists whenever the API does (sign-in on, as every `/api/v1` route); with no app in use the
  table stays empty, and nothing in the morning run reads it until B29 (EI-11).

## Options considered

- *The app sends `segment_id`.* Simpler, but only story segments have one, and the server would have
  to check it anyway. The index covers every chapter and is checked against one list.
- *Infer complete and skip on the server from a stream of positions.* More data sent, more to get
  wrong, and the player already knows. Rejected.
- *Reject the whole batch on one bad event.* The app could never empty its queue. Rejected.

## Revisit when

B29 needs a signal these four kinds cannot give (for example listening speed), or a second client
(a web player) starts sending events.
