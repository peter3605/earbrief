# 0039: What the iPhone's Today says when there is no new episode

Date: 2026-12-29. Story: EAR-B50 (EAR-B52 and B53 use the topic sections). Extends 0017 and 0038. Contract: `docs/specs/ios-app.md`,
"Today and Earlier", and `docs/specs/api.md`.

## Why

- `AppMissed` says an episode "couldn't be made". The API never says so, and the app may not guess: before the daily run, and on a day the box is
  down, "no episode yet" looks the same as "missed".
- `AppOffline` offers a downloaded episode. Today a downloaded episode cannot be played offline at all: the player first fetches
  the episode's details, and a launch without a network never gets past the session check.
- `AppMaking` colours the listener's topics by section, which `GET /topics` does not give.

## Decision

- **The server says when a day was missed.** `GET /api/v1/episodes` gains `missed`, a date or null, worked out from facts it has: the daily run
  for that date finished, and this listener has nothing published for it. The app shows `AppMissed` for that only.
- **`GET /api/v1/topics` gains `section` per topic,** from the same file as the stories' sections. The app never maps topics itself.
- Both are additive and optional. An app without them, or a server without them, behaves as today.
- **The app keeps a small copy of what it last loaded:** who is signed in, the episode list, and the details of the newest and the downloaded
  episodes, without their signed links. It makes a launch and a downloaded episode work without a network. It goes when the login ends,
  like the downloads.
- **"No episode today", not "this morning".** With one New York run a day, it is not morning for everyone (decision 0036). The sentence about the next
  one is the server's `listener.delivery`.
- **"You're offline" only when the phone is.** When the phone has a network and the server does not answer, it says so instead.

## Rejected

- *The app works out a missed day from the clock:* it would hold a copy of the schedule, and be wrong whenever the schedule moves.
- *Downloading each episode by itself:* it uses the listener's data and storage unasked. Not in the story.
- *URLCache for offline replies:* it would write the signed audio links to disk (EI-8).
