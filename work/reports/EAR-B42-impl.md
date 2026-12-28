# EAR-B42 implementation report

Status: DONE
Summary: Each story's section is worked out from the item heard and shown in the episode detail and
the player's chapters; the episode list has each story's section and length. No template or iOS change.

Files changed:
- config/sections.yaml (changed): `display` mapping (key and label per section)
- src/earbrief/sections.py (changed): `SectionTag`, `Sections.tag`, `display` parsing
- src/earbrief/publish.py (changed): `load_segments_many`, so the list loads all segments in one query
- src/earbrief/episodes.py (changed): `story_sections`, `StoryLength`, `stories`, `SegmentView.section`
- src/earbrief/web/app.py (changed): `section` in `player_context` chapters
- src/earbrief/web/api.py (changed): `SectionOut`, `StoryOut`, `EpisodeListItemOut`, `SegmentOut.section`
- docs/api/openapi.json (changed): regenerated
- tests/test_story_sections.py (new), tests/durations.json (2.2 s for it)
- tests/test_api_listener.py (changed): expected list reply, see below
- README.md (changed): the `display` mapping and the new API fields

Done when (tests in tests/test_story_sections.py unless named):
- Section by code from the item heard: `test_the_section_is_the_item_heard_not_the_canonical_item`
- Player chapters and detail, null on open, close, local, unmapped: `test_the_players_chapters_carry_...`,
  `test_the_list_and_the_detail_agree_...`, `test_the_sources_first_topic_decides_...`
- List equals detail; null without timed stories; fixed queries: `..._agree_...`,
  `test_an_episode_without_timed_stories_lists_null`, `test_the_list_runs_the_same_queries_...` (3 for 1 and 50)
- No other listener's data: `test_another_listeners_episode_ids_give_nothing`, `..._newsletter_says_nothing`,
  `test_a_primary_only_source_...`, `test_another_listeners_list_has_none_of_it`
- Unreadable file (missing, bad YAML, bad shape): `test_a_broken_sections_file_...`
- Schema: regenerated; test_api.py passes; `scripts/ios-test.sh` ends `== ios checks passed`
- Narrowed suite: story_sections, sections, why, why_probes, api, api_probes, api_listener,
  api_listener_isolation, primary_only, episodes, player, listen_events(_probes), script, opening,
  publish, web, account_pages, multi_listener, run, shards. All pass.

Tests: scripts/test.sh in runs of up to three files; all passed, none skipped or failed. Last line of
the final run (isolation, multi_listener, run; 47 passed): `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: `test_api_listener.py::test_the_list_holds_this_listeners_published_episodes_newest_first`:
each list entry now carries `"stories": None`, which the brief adds.
Deviations from the brief: none
Questions for the orchestrator: not part of this story, seen while reading: for a segment with no `item_id`,
the existing chapter title (`publish.load_segments`) and lead source (`episodes._RATED_SEGMENTS`) use the
canonical item without `VISIBLE_RAW_ITEM`, so they could show another listener's newsletter headline on an
old segment (EI-4). The new section does filter it. Should this be filed as a story?
