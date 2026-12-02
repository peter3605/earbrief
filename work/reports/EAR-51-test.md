# EAR-51 test report (round 2)

Status: PASS
Suite: scripts/test.sh, exit 0, 0 skipped (skips count as failures), 0 failed. Last line: `== all checks passed`. My `| tail -15` cut off the pytest count; round 1 had 1436 passed, and this round adds 3 of the implementer's tests and 3 of mine.

Done when:
- 15-25 topics meeting rules 1-8, real file loaded through `load_topics`: proven by test_the_real_catalog_loads_and_meets_every_rule and test_the_stored_catalog_matches_the_real_file. The file has exactly 15, the lower bound.
- A non-beta topic with fewer than 2 outlets fails, and two feeds of one publisher count as one: proven by test_a_rule_breaking_topic_fails_the_loader (rule 5) and test_two_feeds_of_one_publisher_are_one_outlet
- `region: dc` on the two DC topics: proven by test_the_dc_topics_carry_region_dc
- New sources have `keep` rows and the terms tests pass: proven by test_every_source_proposed_for_ear52_has_a_keep_row and test_source_terms.py. The NPR Science row and its test change are accepted under the brief's "## Changes", and the pin (exactly ESPN NBA and NPR Science) holds. The source-terms header now names NASA, an EAR-51 candidate, and the existing test phrases still pass.
- `sources sync` is idempotent, disables dropped topics, exits 2 on an invalid file without changing anything, and skips a missing file: proven by the test_the_sync_command_*, dropped, invalid and missing-file tests in test_topics.py
- Fix 1, name collisions: proven by test_a_rekeyed_topic_can_keep_the_name_a_disabled_topic_held and test_two_topics_can_swap_names, plus my rotation and take-back tests below. My round-1 probe (re-keying under a disabled topic's name) now passes.
- Fix 1, a database error exits 2 with one line and changes nothing: the implementer's test fakes the IntegrityError and does not check rollback. My test_a_real_database_error_in_the_topics_sync_exits_two_and_rolls_back triggers a real UniqueViolation and checks that the topics and sources rows are unchanged.
- The morning run survives a broken topics file: proven by test_run.py test_a_topics_failure_does_not_stop_the_runs_source_sync (it runs in a savepoint and catches any Exception)
- `check --max-age-days`: proven by the max_age tests in test_sources.py; the existing check tests are unchanged
- Migration up and down with rows: proven by test_migration_0021_upgrades_and_downgrades_with_rows
- README "The source allowlist": updated (checked in round 1, unchanged since)
- scripts/test.sh passes: see the line above

Tests added (round 2):
- tests/test_topics.py: three topics rotating names; a disabled topic returning and taking its name back from the topic that borrowed it; a real database error in `sources sync` exits 2 with one line and no traceback, and every row is rolled back (the fixture wraps `_begin` in a savepoint, as `engine.begin()` does)

Failures: none

Beyond the brief:
- Low: `_FREE_NAMES` renames a displaced topic to the literal `(freed) <key>`. If a file gives that exact name to another topic, the sync raises a UniqueViolation. It now exits 2 cleanly with nothing changed, and my real-error test relies on exactly this case. Not realistic input.
- Info: a dropped topic keeps the name `(freed) <key>` only while another topic holds its old name. This is the implementer's stated deviation and is harmless: nothing shows a disabled topic.

Notes: scripts/test.sh takes more than 10 minutes on this machine.
