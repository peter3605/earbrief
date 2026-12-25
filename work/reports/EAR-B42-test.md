# EAR-B42 test report

Status: PASS
Suite: scripts/test.sh, narrowed (rule 14) to 24 files in 8 runs: 621 passed, 0 skipped, 0 failed.
27 live-model tests were deselected by default. Last line of every run, the final one included:
`== all checks passed`. The full suite was not run; CI on the pushed commit stands in for it.
`scripts/ios-test.sh`: `== ios checks passed`

Done when (test_story_sections.py = S, test_story_sections_probes.py = P):
- Section by code, from the item heard: proven by S `..._is_the_item_heard_not_the_canonical_item`
- In the player's chapters and the detail; null on open, close, local, unmapped: proven by
  S `test_the_list_and_the_detail_agree_...`, S `..._an_unmapped_one_has_no_section`,
  P `test_the_owners_page_gets_the_owners_sections`, P `test_the_account_page_gets_...`
- List has section and length, equal to the detail's; null without timed stories; fixed queries:
  proven by S `..._agree_...`, S `..._lists_null`, S `..._same_queries_for_one_episode_as_for_fifty`
  (3 for 1 and for 50), P `test_the_list_keeps_episodes_apart_and_matches_each_detail`
- Another listener's data never appears: proven by S `test_another_listeners_episode_ids_give_nothing`,
  S `..._another_listeners_newsletter_says_nothing`, S `test_a_primary_only_source_...`,
  P `test_a_heard_item_the_listener_may_not_see_...`
- sections.yaml unreadable: proven by S `test_a_broken_sections_file_...` (API: missing, bad YAML,
  bad shape) and P (both player pages render, sections null)
- openapi.json regenerated, iOS passes: proven by the committed-schema test in test_api.py and the iOS run
- Narrowed suite: all the files the brief names pass, plus run, shards, publish, web, account pages,
  multi_listener, api and why probes

Tests added:
- tests/test_story_sections_probes.py (6 tests): a hidden heard item gives null and does not fall back
  to the canonical item; several episodes in one list, one with an untimed story in the middle; both
  player pages; one extra query for listens. tests/durations.json has 1.2 s for it

Failures: none
Beyond the brief:
- Pre-existing, EI-4, worth a story: I agree with the implementer from reading the code (not tested).
  `publish._SEGMENTS` (chapter title) and `episodes._RATED_SEGMENTS` (title, url) use the canonical item
  without `VISIBLE_RAW_ITEM` when `item_id` is null. This change neither adds nor widens it.
- Low: the list now runs `publish.chapters` for every episode, so one with `start_ms` set and its last
  `end_ms` null would fail the whole list, not just its own page. `tts.py` sets both in one UPDATE, so
  I found no way to reach it.
Notes: none
