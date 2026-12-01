# EAR-38 implementation report

Status: DONE
Summary: Added the New York Post NFL, NBA and NHL feeds and Pro Football Talk (NBC Sports) as outlets at 0.80 (proposed, EAR-38), so a game ESPN and one of them both carry reaches `independent_source_count = 2` and is eligible. ESPN's score and every rule are unchanged.

Files changed:
- config/sources.yaml (changed): four new sports entries, a comment block on what this changes and does not, and rejected candidates
- tests/test_sources.py (changed): sync adds the four by name at 0.80; a second sync changes nothing
- tests/test_eligibility.py (changed): real-allowlist cluster + eligibility tests (ESPN alone excluded; ESPN + Post, ESPN + PFT give one eligible story with count 2)
- README.md (changed): "The source allowlist" describes the sports gap and how it is closed
- docs/checklists/after-merge.md: already held the EAR-38 items, not touched by me

Verification (plain fetches, 2026-12-01; all newest entries within 14 h, "now" = 12-01 06:xx UTC):
- nypost.com/nfl/feed/: 200, 20 entries, newest 12-01 00:28 -0500, MNF Panthers-Bucs result (AP recap, credited AP); own staff stories otherwise
- nypost.com/nba/feed/: 200, 20 entries, newest 12-01 00:33 -0500, own game stories (Nets-Thunder, Lakers-Rockets)
- nypost.com/nhl/feed/: 200, 20 entries, newest 12-01 00:30 -0500, own game story (Rangers-Hurricanes)
- profootballtalk.nbcsports.com/feed/: 200, 30 entries, newest 11-30 23:36 -0500, MNF "Panthers crush Bucs 38-20" plus live updates; own staff
- Rejected (in the yaml comments): Yahoo Sports NFL (re-runs other outlets' copy, blank authors), CBS NFL (betting), Sporting News (previews/viewing guides), Fox Sports API (needs unadvertised partner key), USA Today 402, SI 404, The Athletic 403, nfl.com no feed, NYT ProFootball (3+ days stale)
- `uv run python -m earbrief.sources check`: all four "ok" (NY Post NFL 20, NBA 20, NHL 20, PFT 30 items); "35 of 35 enabled sources ok"

Done when:
- New independent outlet with evidence and rejects in comments: above and config/sources.yaml
- sources check passes: output above
- sync adds by name, second sync no-op: test_sync_adds_the_sports_corroborating_outlets_and_a_second_sync_changes_nothing
- cluster + eligibility: test_espn_alone_on_an_nfl_game_is_single_source_and_excluded; test_espn_and_a_second_outlet_on_one_nfl_game_make_one_eligible_story (both outlets)
- existing allowlist tests pass: test_every_allowlist_topic_comes_from_the_interests_file, test_every_allowlist_entry_satisfies_the_sources_table
- README: done
- scripts/test.sh: FRESH_DB=1 run, "all checks passed", 0 skipped (pytest count line was cut off by my tail; tests/test_eligibility.py + tests/test_sources.py rerun: all pass)

Tests: scripts/test.sh, all passed, 0 skipped, 0 failed (exact pytest count not captured)
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: three Post feeds plus PFT (four entries from two outlets). README case-study figures ("32 allowlisted sources" in the diagram and table) left as they are, since the brief does not ask to change the case study; the live count is now 36 entries.
Questions for the orchestrator: The Post's NBA/NHL feeds are New York-focused, so the Capitals and Wizards remain mostly ESPN-only (stated in the yaml and README). Is that acceptable, or should a follow-up look at another outlet?

## Fix round 1

Status: DONE
Summary: Built docs/decisions/0001: sources have a `publisher`, and cluster counts an item's origin as `cites_source`, else publisher, else name. The tester's two failing tests now pass unmodified.

Files changed:
- migrations/versions/0019_source_publisher.py (new): nullable `sources.publisher text`; downgrade drops the column
- src/earbrief/sources.py (changed): `SourceSpec.publisher` (optional, non-blank string); sync writes it and includes it in the no-op comparison
- src/earbrief/cluster.py (changed): `Member.publisher` (default None); `_MEMBERS` selects it; `independent_source_count` uses `cites_source or publisher or source`; docstring updated
- config/sources.yaml (changed): `publisher` on ESPN x5, New York Post x3, BBC x4, NPR x2, CNBC x2, Pro Football Talk ("NBC Sports")
- tests/test_cluster.py (changed): `member()` helper takes `publisher`; three new tests (two ESPN feeds count 1; a credit "ESPN" matches publisher ESPN; no publisher behaves as before)
- tests/test_sources.py (changed): publisher written and second sync no-op; changed publisher is an update; blank publisher rejected; `stored()` selects publisher
- README.md (changed): "The source allowlist" explains `publisher`; case-study count 36 (diagram and table)
- docs/checklists/after-merge.md: EAR-38 Monday item already has `--grep <an NFL team>`; not touched

Done when (fix round):
- Migration 0019 with working downgrade: applied by scripts/test.sh; downgrade is a single DROP COLUMN (not exercised by a test)
- Tester's two tests pass unmodified: test_a_post_item_crediting_espn_does_not_corroborate_espn, test_one_publisher_across_two_of_its_feeds_is_one_outlet
- Cluster tests: the three added to tests/test_cluster.py
- README, case-study count: done

Tests: scripts/test.sh, "all checks passed", 0 skipped, 0 failed (pytest count line cut off by my tail)
Migrations: 0019: adds nullable sources.publisher; downgrade drops it
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none

## Fix round 2

Status: DONE
Summary: Credits now resolve through the publisher map (decision 0001). An item's origin is the old key `outlet_key(cites_source or source)` passed through `aliases.get(k, k)`, so the count can only fall. `Member.publisher` is removed.

Files changed:
- src/earbrief/cluster.py (changed): `independent_source_count(members, aliases=None)`; new `publisher_aliases(conn)` (one `SELECT name, publisher ... WHERE publisher IS NOT NULL` per `cluster` run); `_refresh` takes the aliases; `_MEMBERS` and `Member` lose `publisher`; docstring updated
- tests/test_cluster.py (changed): `member()` drops `publisher`; pure tests take an aliases map: two ESPN feeds = 1, credit "ESPN" on a Post item next to ESPN NFL = 1, Pro Football Talk + a Post credit "Pro Football Talk" = 1, NPR News + a credit "NPR News" = 1, no publisher = own outlet
- tests/test_eligibility.py (changed): new `test_a_post_item_crediting_pro_football_talk_does_not_corroborate_it` (database path, `single_source`)

Done when (fix round):
- Review's pure tests: the PFT and NPR cases in tests/test_cluster.py
- Database path: the new test in tests/test_eligibility.py
- Existing ESPN, Post and AP tests pass unmodified: yes

Tests: scripts/test.sh, 1122 passed, 18 deselected, 0 failed (ruff check and format clean)
Migrations: none new (0019 unchanged; the column is still used)
Paid calls: none
Tests whose expected result changed: none. The three round-1 pure cluster tests were rewritten to pass aliases instead of `Member.publisher`; same behaviour asserted.
Deviations from the brief: none
Questions for the orchestrator: none
