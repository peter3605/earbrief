# EAR-38 test report

Status: PASS
Suite: scripts/test.sh, 1126 passed, 0 skipped, 0 failed (18 deselected: the opt-in `script_regression` live-model marker, as in CI). Lint, format, alembic upgrade and Worker tests passed; "== all checks passed". 1122 (implementer, fix round 2) + 4 added by me = 1126.

Earlier rounds: round 1 FAIL (laundering via credit "ESPN"; one publisher's feeds counting twice); round 2 PASS; the review then found that credits were not resolved through the publisher map (CHANGES). This is round 3, after fix round 2.

Done when (brief):
- New independent outlet with evidence and rejected feeds in the comments: met (NY Post NFL/NBA/NHL, PFT at 0.80 "proposed, EAR-38"). I did not check this over the network.
- `sources check`: evidence is in the impl report only (run by hand, by design)
- Sync adds by name, second sync no-op: test_sync_adds_the_sports_corroborating_outlets_and_a_second_sync_changes_nothing
- ESPN + new outlet = one eligible story with count 2; ESPN alone single_source: test_espn_and_a_second_outlet_on_one_nfl_game_make_one_eligible_story[both], test_espn_alone_on_an_nfl_game_is_single_source_and_excluded
- Allowlist tests pass: test_every_allowlist_topic_comes_from_the_interests_file, test_every_allowlist_entry_satisfies_the_sources_table
- README: met (checked by reading). scripts/test.sh: passes.
Fix round 2:
- Credits go through the publisher map, and the review's tests exist: the pure PFT/NPR tests (test_a_credit_naming_a_feed_matches_that_feeds_own_items) and the database-path test test_a_post_item_crediting_pro_football_talk_does_not_corroborate_it. The ESPN, Post and AP database tests are unchanged from git and pass.
- The rewritten round-1 pure tests still assert the same behaviour, and the change is visible in the diff. The two-feeds test and test_a_credit_matches_a_publisher fail when aliases are dropped (mutation run). test_a_source_without_a_publisher_is_its_own_outlet is weak: it passes under both mutations, and "NPR News" is now in its ALIASES. My no-aliased-name property test covers that case better. Its ALIASES map is written by hand, not read from the yaml; my map-equality test closes that gap.
- "The count can only fall": proven by the tests I added (below). They are written against an independently re-written old formula. Under a mutation that aliases a feed but never a credit (the round-1 bug), the property test FAILS. Under a mutation with no aliases it also FAILS, through its "some pair must fall" guard.

Tests added (tests/test_cluster.py):
- test_publisher_aliases_never_raise_a_count_over_the_real_allowlist: aliases from the checked-in yaml. Checks every (source, credit) pair against every other pair, plus 3000 seeded random stories of 1 to 8 items. The new count is never above the old one, and some pairs do fall.
- test_items_touching_no_aliased_name_count_exactly_as_before: with no aliased feed or credit, the count equals the old one, with and without aliases.
- test_the_database_publisher_map_matches_the_allowlist: after sync, `publisher_aliases(conn)` equals the map built from the yaml (PFT -> "nbc sports").
- test_a_stored_count_is_the_aliased_count_and_never_above_the_old_one: `cluster` on one story of 7 items: two ESPN feeds, a credit "ESPN", PFT plus a credit naming it, NPR News plus a credit naming it. Old count 5, stored count 3.

Failures: none

Beyond the brief:
- The alias map is one step only. If a feed's name ever equals another feed's publisher key, and that feed has a publisher of its own, the two would not chain. No allowlist entry does this today. It still cannot raise a count. Low.
- Credits such as "PFT" or "ProFootballTalk" still match nothing (the review's note). Low.
Notes:
- Before the first scripts/test.sh run, I once ran `uv run pytest tests/test_cluster.py -k ...` directly instead of through the script. That run's fixture truncates inside a transaction and rolls back.
- The mutation check was a scratch script that swapped the function inside the test module. No source file was changed.
- Full run about 4m40s. Nothing was flaky.
