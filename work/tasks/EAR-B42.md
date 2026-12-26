# EAR-B42: Give each story a section

Story: https://app.notion.com/p/440074d920fe81d39cf4c232e846c9b0
Depends on: none

## Goal
Pages and the app can tell which section each story is in, and how long it is.

## Context to read
- `docs/specs/story-sections.md`: the contract. `docs/specs/episode-structure.md`: the spoken label.
- `config/sections.yaml`, `src/earbrief/sections.py`, `src/earbrief/episodes.py`,
  `src/earbrief/why.py` (the pattern for the heard item and visibility), `src/earbrief/publish.py`
  (`load_segments`, `chapters`), `src/earbrief/web/api.py` (`EpisodeOut`, `SegmentOut`,
  `get_episodes`, `get_episode`), `src/earbrief/web/app.py` (`player_context`).
- `tests/test_sections.py`, `tests/test_why.py`, `tests/test_api_listener.py`,
  `tests/test_primary_only.py`, `ios/EarbriefTests/OpenAPISchemaTests.swift`.
- README near line 591 (sections) and line 1462 (the schema).

## What to build
- Everything in `docs/specs/story-sections.md`.
- `player_context` has a caller for the owner's page and one for account pages; both pass the right
  `listener_id` already. Do not add a second way to choose the listener.
- README: the `display` mapping, and the new fields where the API is described.

If the new code fails: the morning run reads `sections.yaml` through the same `load()`, so the
shipped file must parse; a test loads the real file. The feed does not use this code.

## Out of scope
- Any template, CSS or iOS change. The sample episode (EAR-B43). Storing the section in a table.
- The spoken label, the prompts and the opening checks.

## Done when
- [ ] A story segment's section comes from `config/sections.yaml` by code, using the item heard
      (a test where `segments.item_id` and the canonical item are in different sections).
- [ ] It is in `player_context`'s chapters and in the episode detail; null on the open, close and
      local segments, and for an unmapped topic.
- [ ] The episode list has each story's section and length, equal to the detail's; an episode
      without timed stories gives `stories: null`; the number of queries does not grow with the
      number of episodes.
- [ ] Another listener's data never appears: their episode ids give nothing; a story whose fallback
      item is another listener's private newsletter, or `primary_only` for a non-primary, gives null.
- [ ] `sections.yaml` unreadable at request time: replies still come, with null sections.
- [ ] `docs/api/openapi.json` is regenerated, its test passes, and `scripts/ios-test.sh` passes.
- [ ] The narrowed suite passes: new tests, the files above, the web player and listen-events tests,
      and the script and opening tests that read `sections.py`.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a
time. `FRESH_DB=1` in front clears rows left by a killed run. Add each new test file's measured time
to `tests/durations.json`, then run `tests/test_shards.py`. If the simulator or Xcode tools are
missing, say so in the report and do not work around it.

## After merge
None.

## Paid calls
None.

## Invariants
- EI-4: sections come only from this listener's own episodes and items visible to them.
- EI-8: no log line carries a title or a topic. EI-11: a bad config file never fails a reply.
