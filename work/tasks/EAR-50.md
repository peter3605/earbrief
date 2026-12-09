# EAR-50: Keep forwarded newsletters out of other listeners' episodes

Story: https://www.notion.so/429074d920fe810cb35df0b7509c9db0
Depends on: none

## Goal
An item that arrived by email-in is private to the primary listener: for any other listener it is
never heard, never shown, and never counted toward a story's sources or trust. The primary's
episodes are unchanged.

## Context to read
- `docs/specs/private-items.md`: the contract. Follow it exactly.
- `docs/decisions/0004-private-items.md`: why. `docs/decisions/0001-sources-have-a-publisher.md`:
  how outlets are counted.
- `src/earbrief/email_in.py` `store`; `src/earbrief/cluster.py` `independent_source_count`,
  `publisher_aliases`, `canonical`, `_MEMBERS`; `src/earbrief/eligibility.py` (the single-source
  rule reads `independent_source_count` and `max_trust` from the candidate).
- `src/earbrief/script.py`: `_CANDIDATE_COLUMNS` (~519), `load_candidates`, `load_stories`, `_pick`,
  `_write` and `_INSERT_SEGMENT`; `rank.Pick`.
- The listener-facing queries named in the spec: `web/app.py` `_STORIES`, `_RATED_SEGMENTS`,
  `_SEGMENT_STORIES`; `publish.py` `_SEGMENTS`; `profile.py` `_RATINGS`.
- `migrations/versions/0017_listeners.py`, `0019_source_publisher.py` (the latest; yours is 0020).
- Tests with two listeners already: grep `tests/` for `listener_id=2` or a second listener fixture.
- `README.md` "Email-in: forwarded newsletters" (~205).

## What to build
- Migration 0020 per the spec (both columns, backfill, index, downgrade).
- `email_in.store` writes `listener_id = PRIMARY`.
- The per-listener story view in the candidate load, per the spec: visible members, representative
  item, counts and max trust over visible members; stories with no visible member left out. Reuse
  `cluster.independent_source_count`, `cluster.publisher_aliases` and `cluster.canonical` (or the
  same ordering); do not write a second counting rule. The ordering of candidates must not change
  for the primary.
- `Pick` carries the representative item id; `_write` stores it in `segments.item_id`.
- The five listener-facing queries read `COALESCE(g.item_id, st.canonical_item_id)`.
- README "Email-in": one short paragraph saying forwarded items belong to the primary listener,
  never reach another listener's episode, and never count toward another listener's sources.

## Out of scope
- Mapping a forwarder's address to a listener; per-listener email addresses; any setting.
- Changing clustering, the stored story columns, eligibility thresholds or trust scores.
- Admin `why` and `preferences._KNOWN_TOPICS` (spec, "After selection").
- DESIGN.md.

## Done when
- [ ] Migration 0020 upgrades a database that already has email and feed raw_items and segments:
      email rows get `listener_id = 1`, feed rows stay NULL, segments' `item_id` stays NULL; and
      downgrades; test.
- [ ] A message posted to `/email-in` is stored with `listener_id = 1`; test.
- [ ] Two listeners, one story backed by a feed item plus a newsletter (two outlets, feed trust
      below 0.85): the primary's candidate has count 2 and can air it; listener 2's candidate has
      count 1, max trust of the feed only, and is excluded as `single_source`; test (the story's
      own example).
- [ ] A story whose only member is a newsletter is a candidate for the primary and not for
      listener 2; test.
- [ ] A story whose canonical item is a newsletter but has a visible feed member: listener 2's
      candidate takes title, summary, source and section from the feed member; after a fake-provider
      run for listener 2 that airs it, the segment's `item_id` is the feed item, and listener 2's
      show notes (`/feed.xml`), feedback page, chapters and `/listen` show the feed item's title and
      link, never the newsletter's; tests.
- [ ] The primary's candidates (every field and the order) are identical to what the stored
      columns give, on a pool with and without email items; a primary run writes `item_id` = the
      canonical item; test.
- [ ] Old segments with `item_id` NULL still show the canonical item on every page; test.
- [ ] Re-running listener 2's same date gives the same representative items and counts (EI-6);
      test.
- [ ] README "Email-in" updated.
- [ ] Existing tests pass with no expected value changed; `scripts/test.sh` passes (run it to
      completion).

## After merge (Peter)
none

## Paid calls
none: no prompt or payload field changes. (The payload's values for listener 2 come from a
different item; the fields and the prompt are the same.)

## Invariants
- EI-1: credibility rules and thresholds are unchanged; another listener's counts can only fall.
- EI-4: what a listener hears, sees and is counted for comes only from items visible to them.
- EI-6: same date, same inputs, same representative and counts.
- EI-11: no new setting. If the per-listener view fails, the run fails as any load failure does
  today; for the primary it computes the same values as today.

## Changes
Fix round 1 (tester FAIL, work/reports/EAR-50-test.md).
- `script._as_listener_sees` (or wherever the representative is chosen): when the story's
  canonical item is visible to the listener, it is the representative; call `cluster.canonical`
  over the visible members only when it is not. The tester's
  `test_a_visible_canonical_item_stays_the_representative` must pass unchanged.
- The tester's two "beyond the brief" points are accepted as built, and the spec now says so: a
  non-owner's `max_trust` uses the sources' current trust, and their candidates are ordered by the
  representative's importance (as today, by the canonical's). No code change for these.
- Run `scripts/test.sh` to completion.
