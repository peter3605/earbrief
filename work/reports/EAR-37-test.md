# EAR-37 test report

Status: PASS
Suite: scripts/test.sh, 1056 passed, 0 skipped, 0 failed (18 deselected live tests; Worker 15/15)

Done when:
- Links first, with the brief's URLs, before the story list: proven by test_the_notes_open_with_the_feedback_and_player_links, test_the_links_come_before_the_story_list, and (added) test_every_item_opens_with_links_to_its_own_episode (3 items, each with its own episode id)
- Each listener's links carry only its own token, never the other's or FEED_TOKEN: proven by test_each_listeners_feed_links_only_with_its_own_token, plus (added) test_a_repeated_t_parameter_links_with_the_token_that_opened_the_feed
- Rotated token in grace links with itself: proven by test_a_rotated_token_in_its_grace_period_links_with_itself (guest) and (added) test_a_rotated_primary_token_in_its_grace_period_links_with_itself_not_feed_token
- Links resolve with 200: proven by test_the_links_resolve_with_the_same_client (primary) and (added) test_a_second_listeners_links_resolve_for_them_and_not_for_the_primarys_episode
- Token needing escaping gives valid URL in valid XML: proven by test_a_token_needing_escaping_still_gives_a_valid_url_in_valid_xml and (added) test_a_token_with_percent_and_non_ascii_characters_round_trips
- README `GET /feed.xml` bullet: checked by reading; says the notes open with both links and why the request's token is used
- scripts/test.sh passes: yes, twice (before and after the added tests)

Tests added:
- tests/test_web.py: every item of a 3-episode feed opens with links to its own episode; an item with no stories gets exactly the two links, guid and enclosure unchanged; a token with `%`, non-ASCII, `'<>&;#?=` round-trips through parse_qs with no stray fragment and both links return 200
- tests/test_multi_listener.py: primary's first rotation (new token links with itself, FEED_TOKEN in grace links with FEED_TOKEN, neither leaks into the other's feed); guest's links resolve to 200 and the same links aimed at the primary's episode get 404 (EI-4); `?t=A&t=B` opens and links with the same (last) value in all three orderings

Failures: none

Beyond the brief: none found. The guard (`t: str | None`) and the route (`request.query_params["t"]`) read the token separately; they agree today (both take the last value), and the repeated-parameter test now pins that.
Notes: the brief asked for the per-listener test in tests/test_web.py; the implementer put it in tests/test_multi_listener.py, where the listener fixtures live. The behaviour is proven either way. I ran the new tests once with `uv run pytest` before the full scripts/test.sh run.
