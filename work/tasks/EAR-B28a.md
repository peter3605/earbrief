# EAR-B28a: In-app player part 1: app_listen_events table, ingestion service and POST /api/v1/listen-events

Story: https://www.notion.so/429074d920fe8142ad79dd68ae098342 (EAR-B28, part 1 of 2)
Depends on: EAR-B27b (done, 88b1d13)

## Goal
The server can take the app's per-chapter listening events (start, complete, skip, stop), batched
and retried safely, and store them in a new `app_listen_events` table that EAR-B29 will learn from.
Part 2 (B28b) builds the iOS player that sends them.

## Context to read
- `docs/specs/listen-events.md`, section "B28a: server": **the contract** (table, service, route,
  tests). The B28b section is for orientation only.
- `docs/decisions/0018-app-listening-events.md`: what each kind means and why events are refused
  one by one.
- `docs/specs/api.md`: the common rules, "Service module `src/earbrief/episodes.py` (B26b)"
  (`episode_segments`, `NotFound`) and the `RatingIn` strict-integer rule (line ~198).
- `src/earbrief/web/api.py`: the B26b routes, the listener dependency, the `rules` rate limit
  (returned 429, not raised), `_responses`; follow these patterns.
- `src/earbrief/episodes.py`, `src/earbrief/account.py` (`delete_account`) and
  `docs/specs/account-deletion.md` step 5.
- `migrations/versions/0030_apple_sub.py` and earlier: migration style and FK column types.
- `tests/test_api*.py`, `tests/test_account_deletion.py`: the test patterns, including the
  `information_schema` sweep.
- `README.md`, the JSON API section.

## What to build
- Migration `0031_app_listen_events` and the table as the spec says.
- `src/earbrief/listen_events.py` with `EventIn`, `IngestResult`, `ingest` and the constants.
- `POST /api/v1/listen-events` in `src/earbrief/web/api.py`, with `LISTEN_EVENTS_LIMIT = 60` beside
  the other limits.
- Account deletion removes the listener's `app_listen_events` rows (cascade or explicit, whichever
  `delete_account` does for its other tables; either way it must hold with the FKs in place).
- Regenerate `docs/api/openapi.json` the way B26 did.
- README: one line in the JSON API section on the route.

## Out of scope
- Anything in `ios/` (B28b). Any use of the events in ranking, the profile, the bandit or
  `/admin/metrics` (B29). A web player sending events. Any new setting.

## Done when
- [ ] The migration creates the table with its constraints on a database that already has rows, and
      downgrades cleanly. Tested.
- [ ] `ingest` is tested:
      - accepts valid events and stores `segment_id` for story chapters and null for the others,
        with `received_at = now`;
      - rejects, writing no row, an event for another listener's episode, an unpublished one and a
        missing one (EI-4), a chapter index out of range, and an `occurred_at` more than 5 minutes
        ahead or more than 30 days old (and accepts both edges just inside);
      - counts a repeated `client_event_id` within one batch and across two calls as a duplicate;
      - the same `client_event_id` from two listeners is accepted for both;
      - `accepted + duplicates + rejected == len(events)` in every test.
- [ ] The route is tested: 200 with the counts; 422 for an unknown kind, a missing field, a naive
      `occurred_at`, a JSON `true` or a float for an integer, a negative chapter or position, an
      empty list and 101 events; 404 with no bearer and for a user with no listener; 429
      `rate_limited` on the 61st batch in an hour, with nothing ingested from it.
- [ ] Deleting an account removes its `app_listen_events` rows and leaves another listener's;
      the `information_schema` sweep in `tests/test_account_deletion.py` covers the table with rows
      present.
- [ ] No log line contains event contents or a client event id (EI-8); the one log line per call
      has only counts and the listener id. Checked by a test with `caplog`.
- [ ] `docs/api/openapi.json` includes the route, its body and its reply; the existing schema test
      passes.
- [ ] README updated: JSON API section.
- [ ] `scripts/test.sh` ends `== all checks passed`.

## After merge (Peter)
None for this part. The migration runs on deploy as the others do.

## Paid calls
None.

## Invariants
- EI-4: a listener can only add events for their own published episodes; another's is refused
  exactly as a missing one, and nothing tells the caller which.
- EI-8: no IP, user agent or device id stored; no event contents or ids in logs.
- EI-11: no setting; with no app in use the table stays empty and the morning run does not read it.
