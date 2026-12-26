# EAR-B54 test report

Status: PASS
Suite: scripts/test.sh, narrowed (CLAUDE.md rule 14), 9 runs over 25 files: 722 passed, 0 skipped, 0 failed.
Last line of the final run, and of every run: `== all checks passed`. The full suite was not run; CI on the push stands in.

Done when (tests in tests/test_hidden_items.py unless named):
- Story N and nothing private in chapters, player, `/account`, API, show notes, feedback, for (a) and (b):
  proven by `test_a_hidden_item_is_story_n_everywhere_and_nothing_of_it_is_shown` (searches each whole response)
- Admin page: proven by `test_the_admin_page_hides_another_listeners_item_from_the_primarys_episode`
- Same N everywhere, hidden story in the middle: proven by the first test, and by
  `test_two_hidden_stories_around_a_local_segment_keep_one_number_everywhere` (probes file)
- Segment, times, thumb and rating kept, signal counted with no topic: proven by the first test and
  `test_a_hidden_story_can_be_rated_and_counts_with_no_topic`
- Primary unchanged (own newsletter, `primary_only`): proven by
  `test_the_primary_listener_sees_their_own_items_as_before` (literal expected output), plus the existing
  publish, web, player and run tests, whose expectations did not change
- Query scan: proven by `test_every_query_with_the_canonical_fallback_applies_the_visibility_rule`;
  `test_the_scan_catches_a_query_without_the_rule` shows it can fail. I grepped `src/` too: the one exempt
  query, `why._SEGMENTS`, selects an id only, and `_MEMBERS` applies the rule before anything is shown
- README: updated, read and matches the behaviour. Narrowed suite: passes, every area the brief lists was run

Tests added:
- tests/test_hidden_items_probes.py (6 tests, all pass): two hidden stories after a `local` segment; a hidden item
  named by `item_id` itself; the ID3 chapter document; two listeners' episodes in one `load_segments_many` call;
  a guest's own newsletter shown to that guest. Its time is in tests/durations.json.

Failures: none

Beyond the brief:
- Medium, for the orchestrator to judge: publish writes chapter titles into the MP3's ID3 tag. New episodes are
  covered, but the fix does not rewrite MP3s already published, so a guest's old episode that had such a segment
  would still carry the headline in its file. I did not check whether any exist; a backfill is out of scope here.
- Low: the admin page's sources table still lists every source name (the implementer says so too). It is Peter's page.

Notes: I read the tests for whether they could fail; I did not run them against the old code, since I may not
change `src/`. The edit to tests/test_signals.py only follows the rename to `_ratings_query()`; nothing is weakened.
