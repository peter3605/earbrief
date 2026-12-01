# EAR-37 implementation report

Status: DONE
Summary: Each feed item's notes now open with "Rate this episode" and "Play in the browser" links built with the token the feed request carried. The feed route passes that token to `build_feed`.

Files changed:
- src/earbrief/web/app.py (changed): `build_feed(token=)`, `_description(links=)`, route passes `t`
- tests/test_web.py (changed): order/URLs, resolve, awkward-token tests; one assertion adjusted
- tests/test_multi_listener.py (changed): per-listener token and rotated-grace-token tests
- README.md (changed): `GET /feed.xml` bullet

Done when:
- Links first, with URLs: test_the_notes_open_with_the_feedback_and_player_links, test_the_links_come_before_the_story_list
- Primary/second listener tokens only: test_each_listeners_feed_links_only_with_its_own_token
- Rotated token in grace: test_a_rotated_token_in_its_grace_period_links_with_itself
- Links resolve (200): test_the_links_resolve_with_the_same_client
- Awkward token, valid XML/URL: test_a_token_needing_escaping_still_gives_a_valid_url_in_valid_xml
- README: updated
- scripts/test.sh: passes ("all checks passed")

Tests: scripts/test.sh, all passed (last full count seen: 1047 passed before 3 test fixes, then all passed), 0 skipped, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed: test_the_description_lists_the_stories_with_source_links: counts ">source</a>" (3) instead of "<a href=" since the notes now hold two more links
Deviations from the brief: none. `token` defaults to None (no links) so other callers of `build_feed` are unchanged. The feed route always passes it. The after-merge checklist entry already existed.
Questions for the orchestrator: none

## Fix round 1

README test command now `uv run pytest tests/test_web.py tests/test_multi_listener.py -k "links or notes or token_needing or round_trips"`; --collect-only confirmed it selects all 12 EAR-37 tests, including the tester's.
