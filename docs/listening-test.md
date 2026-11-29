# Listening test: ground truth for sessionization

One scripted listening session in a real podcast app, recorded so the
sessionizer (EAR-26) has a known answer to reproduce, and so design open
question 3 (how much listening data prefetch destroys) has a measured answer.

**Finding, in one line:** Apple Podcasts on iOS 26.6.2 fetches the whole
5.8 MB episode within two seconds of pressing play, so the range requests
`/audio/<id>.mp3` sees carry no information about what was listened to. The
scripted skip and stop never reached the server.

## The session

| | |
|---|---|
| Episode | id `6`, 2026-11-26, 5,797,548 bytes, 8 segments (positions 0-7) |
| App | Apple Podcasts, iOS 26.6.2, iPhone |
| Mode | streaming: auto-download off, no local copy of the episode before play |
| Network | home Wi-Fi throughout (one public IP) |
| When | 2026-11-26, play pressed 23:37 ET (2026-11-27 04:37 UTC) |

Segment start positions, from `listen_events.position_ms` (the same as
`segments.start_ms`):

| position | starts at | | position | starts at |
|---|---|---|---|---|
| 0 | 0:00.0 | | 4 | 2:47.4 |
| 1 | 0:12.7 | | 5 | 3:51.1 |
| 2 | 0:27.9 | | 6 | 4:58.8 |
| 3 | 1:41.9 | | 7 | 6:00.0 |

The script counts chapters from 1 with the intro as segment 1, so script
segment *n* is `segments.position` *n*-1. As played:

1. Play from the start; let segment 1 (position 0, the intro) finish.
2. Skip to the next chapter during segment 2 (position 1). The script said
   "about 20 s in", but position 1 is only 15.2 s long, so the skip came
   early in it, or just after it had ended.
3. Let segment 3 (position 2) play.
4. Stop partway through segment 4 (position 3). Do not resume.

So the expected derived events are: position 0 complete, position 1 skip,
position 2 complete, position 3 start, nothing after position 3. The data
below can't show any of that, so the skip's exact timing doesn't matter
for this run.

## What the server logged

`listen_events` for the episode, one row per request per segment overlapped
(collapsed here to one line per request). Hashes are the first 8 characters.

| ET | request | `Range` header | bytes served | ip | ua | what it is |
|---|---|---|---|---|---|---|
| 07:45:03 | `e1853559` | *(none)* | 0-5797548 | `171b5055` | `6a7137e7` | probably the app's morning auto-download (a different user agent from playback) |
| 23:37:35 | `797759b1` | `bytes=0-1` | 0-2 | `171b5055` | `00866e93` | **session**: size probe (ID3 tag, `segment_id` NULL) |
| 23:37:35 | `081915fb` | `bytes=0-5797547` | 0-5797548 | `171b5055` | `00866e93` | **session**: the entire file as one range |
| 23:37:37 | `90b25fd4` | *(none)* | 0-5797548 | `171b5055` | `00866e93` | **session**: the entire file again, plain GET |
| 23:38:59 | `28b3f9b7` | `bytes=0-1023` | 0-1024 | `171b5055` | `5892dfa8` | laptop `curl` smoke test - exclude |
| 23:45:01 | `3b61f5fd`, `a7aa7fc4`, `e019fcaa` | none, `bytes=0-1`, `bytes=0-5797547` | whole file | `f8bb1f30` | `3d7249fc` | Safari on cellular, checking `FORWARDED_ALLOW_IPS` - exclude |

Nothing arrived from the phone after 23:37:37, although playback continued
for minutes and included a chapter skip.

The query, run on the box (the `q` helper runs SQL in `earbrief-api`):

```sql
SELECT to_char(le.created_at AT TIME ZONE 'America/New_York','HH24:MI:SS') AS et,
       left(le.request_id::text,8) AS req, s.position, le.range_header,
       le.range_start, le.range_end, le.position_ms,
       left(le.ip_hash,8) AS ip, left(le.ua_hash,8) AS ua
FROM listen_events le LEFT JOIN segments s ON s.id = le.segment_id
WHERE le.episode_id = 6 ORDER BY le.created_at, le.id;
```

## What it shows

- **Logging works.** Every request was logged, `request_id` groups a
  request's rows, a range that covers only the ID3 tag gets `segment_id`
  NULL, and a request with no `Range` header is logged as the whole file
  against every segment, as EAR-24 intended.
- **Client addresses are real.** The cellular request hashed to a different
  `ip` (`f8bb1f30`) from home Wi-Fi (`171b5055`), so uvicorn is reading
  Caddy's `X-Forwarded-For`. The phone on Wi-Fi and the laptop share
  `171b5055` because they share one home connection, which also means `ip`
  alone does not separate devices on one network; `ua` does.
- **Prefetch destroys all of it, for this app.** Apple's media stack probes
  the size, then requests the whole file, and plays from its buffer. Safari
  does the same. At a few megabytes an episode is fully buffered before the
  first segment ends, so "requested" says nothing about "heard": a complete,
  a skip and an abandoned episode produce identical requests. The answer to
  open question 3 for Apple Podcasts is: everything below "the episode was
  fetched".
- **Streaming versus auto-download makes no difference here.** The
  auto-download (07:45) and the streamed play (23:37) both fetched the whole
  file; the only difference is the user agent.

## Decision

earbrief must not depend on a particular podcast app: whatever implicit
signal the learning loop uses has to work the same in every app, Apple
Podcasts included. Per-segment outcomes inferred from byte ranges do not meet
that bar, so EAR-26's goal (reproduce complete, skip, start from range
requests) is not achievable as written and needs regrooming, along with the
stories that depend on its events (EAR-31, EAR-B1, EAR-B2, EAR-B3). What
range requests can still give, in every app, is episode-level: fetched or
not, and when.

**Regroomed 2026-11-29 (thumbs-first).** Per-segment outcomes now come from
the feedback page's thumbs (`segment_ratings`), which work the same in every
app. EAR-26 was cut down to the episode-level signal:
`python -m earbrief.sessionize` (also run at the start of every daily run)
collapses each device's burst of requests into one `listen_events` row with
`event='fetch'`. For this session it writes two: the 07:45 auto-download and
the 23:37 playback. It does not try to tell a listen from an auto-download.
EAR-31 learns from thumbs, EAR-B1 and EAR-B3 use thumbs as their outcome,
and EAR-B2 (segment length from drop-off) is parked behind the web player
(EAR-B12), the only place drop-off could be seen.
