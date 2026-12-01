# EAR-50 test report

Status: FAIL
Suite: scripts/test.sh (full, before my tests), 1261 passed, 0 skipped, 0 failed (27 deselected by marker), "all checks passed".
Re-run: scripts/test.sh tests/test_private_items.py tests/test_email_in.py (ruff, format, alembic, pytest): 48 passed, 1 failed.

Done when:
- Migration 0020 backfill/downgrade: proven by test_migration_0020_backfills_email_rows_and_downgrades
- /email-in stores listener_id 1: proven by test_a_posted_newsletter_is_private_to_the_primary_listener
- Feed + newsletter, 2 vs 1, single_source for listener 2: proven by test_a_feed_and_a_newsletter_corroborate_for_the_primary_only (+ my test_load_stories_gives_another_listener_the_visible_representative for load_stories)
- Newsletter-only story: proven by test_a_story_only_a_newsletter_backs_is_not_another_listeners_candidate
- Representative from the feed member, item_id, pages: proven by test_another_listener_reads_the_story_from_the_best_visible_item, test_a_run_writes_the_representative_item_on_each_segment, test_the_guests_pages_show_the_feed_item_never_the_newsletter. The representative rule itself is only partly met (see Failures).
- Primary identical, with and without email; item_id = canonical: proven by test_the_primarys_candidates_equal_the_stored_columns[True/False], test_a_run_writes_the_representative_item_on_each_segment
- Old NULL segments show the canonical item: proven by test_old_segments_without_an_item_show_the_canonical_item_everywhere
- EI-6 re-run: proven by test_the_same_date_gives_the_same_representatives_and_counts (loads twice) and my test_running_another_listeners_date_twice_writes_the_same_items (runs the script twice)
- README "Email-in" updated: checked by reading; correct
- Existing tests pass unchanged: yes (full run above; the only change to an existing file adds a test)

Tests added (tests/test_private_items.py, "Added by the tester"):
- test_a_visible_canonical_item_stays_the_representative: the spec's "canonical item if visible to L" rule when trust has moved since clustering. FAILS.
- test_load_stories_gives_another_listener_the_visible_representative: load_stories path, both listeners
- test_another_listeners_ratings_learn_from_the_item_they_heard: profile._RATINGS reads segments.item_id (guest topic = feed item's)
- test_running_another_listeners_date_twice_writes_the_same_items: EI-6 through script(), same segment item_ids

Failures:
- test_a_visible_canonical_item_stays_the_representative in tests/test_private_items.py: expected listener 2's
  representative = the stored canonical feed item (visible to them), got another visible feed item.
  Likely cause: `script._as_listener_sees` always runs `cluster.canonical` over the visible members of a story
  with a hidden member, instead of keeping the canonical item when it is visible (spec, "Representative item").
  It differs whenever source trust changed after clustering (sources.py's upsert sets trust_score from
  config) and the story was not re-clustered. Fix: if `row["item_id"]` is among the visible members, keep it;
  only otherwise call `cluster.canonical`.

Beyond the brief:
- Same root: for such a story listener 2's `max_trust` uses current trust while the primary's uses the stored
  value. The spec's "highest visible source trust" does not say which; low severity, worth one line in the spec.
- Listener 2's candidates are re-sorted on the representative's importance (impl report says so); spec is
  silent on order for other listeners. Low; no test needed beyond the primary's unchanged order.
Notes: full run took 5m10s. My failing test is left in place, not weakened.

## Round 2

Status: PASS
Suite: scripts/test.sh full run by the orchestrator, not me (my own run was cut off by the handback). Its log
(scratchpad/ear50-suite.log) ends with "1265 passed, 27 deselected, 2 warnings in 304.63s (0:05:04)" and
"== all checks passed", with 0 failed and 0 skipped. ruff, format, alembic and the email worker (15 pass, 0 fail) all pass.

Fix checked:
- `script._as_listener_sees` keeps `row["item_id"]` (the stored canonical item) as the representative when it is
  among the listener's visible members, and calls `cluster.canonical` over the visible members only when it is not.
  This matches the spec's "Representative item".
- test_a_visible_canonical_item_stays_the_representative has the same assertions as in round 1 and is part of the
  1265 that passed. The hidden-canonical path is still covered by test_another_listener_reads_the_story_from_the_best_visible_item.
- The round-1 "beyond the brief" points (current trust in a non-owner's max_trust, order by the representative's
  importance) are now written into docs/specs/private-items.md. Built as the spec says.

Done when: every item is proven by the tests listed in round 1. The representative rule is now fully met.
Tests added: none this round.
Failures: none.
Beyond the brief: none new.
Notes: the "webhook unreachable: TypeError: network down" line in the log is expected output from a worker test, not an error.
