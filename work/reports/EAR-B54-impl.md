# EAR-B54 implementation report

Status: DONE
Summary: every query that falls back to the canonical item now applies the visibility rule, so a hidden
item is "Story N" with no headline, source or link; the row, times and thumb are kept.

Files changed:
- src/earbrief/script.py (changed): `visible_raw_item(listener)`; `VISIBLE_RAW_ITEM` is its default
- src/earbrief/publish.py (changed): rule in `_SEGMENTS`; `story_words(n)` helper
- src/earbrief/episodes.py (changed): rule in `_RATED_SEGMENTS`; `source` None when hidden
- src/earbrief/web/app.py (changed): rule in `_STORIES`, `_SEGMENT_STORIES`; show notes, feedback, admin words
- src/earbrief/web/templates/{feedback,admin}.html (changed): no link for a hidden item
- src/earbrief/profile.py (changed): `_RATINGS` is now `_ratings_query()` (script imports profile, so the import is lazy)
- tests/test_hidden_items.py (new), tests/test_signals.py, tests/durations.json, README.md (changed)

Done when (tests in tests/test_hidden_items.py):
- Story N, nothing private in any response, cases (a) and (b): `test_a_hidden_item_is_story_n_everywhere_and_nothing_of_it_is_shown`
- Admin page: `test_the_admin_page_hides_another_listeners_item_from_the_primarys_episode`
- Same N in chapters, show notes, feedback (hidden story in the middle): the first test
- Segment, times, thumb, rating, profile with no topic: the first test and `test_a_hidden_story_can_be_rated_and_counts_with_no_topic`
- Primary unchanged (own newsletter, primary_only): `test_the_primary_listener_sees_their_own_items_as_before` (chapters compared exactly)
- Query scan: `test_every_query_with_the_canonical_fallback_applies_the_visibility_rule`, `test_the_scan_catches_a_query_without_the_rule`
- README: under "Email-in", after "Forwarded items are private"

Tests: narrowed `scripts/test.sh` runs of hidden_items, publish, web, player, shards, why, why_probes, sections,
story_sections(_probes), primary_only, private_items, profile, api_listener, signals, preferences, episodes,
account_pages(_probes), admin, admin_auth, listen_events, multi_listener: all passed, 0 failed, 0 skipped
reported. Full suite not run (CLAUDE.md rule 14). Last line of the final run: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none. `test_every_reader_uses_the_one_signals_definition` reads
`profiles._ratings_query().text` instead of `profiles._RATINGS.text`; the assertions are the same.
Deviations from the brief: the query scan has one exemption, `why._SEGMENTS`'s
`COALESCE(...) AS own_item_id`: it selects only an id, used to order outlets that `why._MEMBERS` has already filtered.
The admin page's sources table still lists every source name, including a hidden item's; only its story list is affected.
Questions for the orchestrator: none
