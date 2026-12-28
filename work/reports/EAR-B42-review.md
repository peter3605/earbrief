# EAR-B42 review report

Verdict: PASS
Summary: The change builds the spec as written and nothing beyond it. Sections come from config by
code, the list and the detail share `publish.chapters`, and one new query carries both the listener
and the visibility rule. No blockers and nothing that should be fixed first.
Checked: full diff and both new test files. I ran test_story_sections, its probes and test_sections:
39 passed, `== all checks passed`. I did not rerun the other narrowed files or `scripts/ios-test.sh`.

Findings:
- [Note] src/earbrief/episodes.py:187: the warning does not say what kind of failure it was, so a
  missing file and a bad edit look the same in the log. `type(exc).__name__` would tell them apart
  without content (EI-8). The spec asks only for one line without content, so this is optional.
- [Note] src/earbrief/publish.py:352: the list now runs `chapters()` for up to 50 episodes, so one
  episode whose last timed segment has no `end_ms` would fail the whole list. `tts.py:585` sets
  both columns in one UPDATE, so I found no way to reach it (the tester says the same).
- [Note] src/earbrief/sections.py:79: a malformed `display` entry also makes `load()` raise in the
  morning run (`script.py:738`). The spec asks for this, and tests load the shipped file, so a bad
  edit fails CI before it can deploy.

Invariants checked: all hold for this change.
- EI-4: `_SECTION_TOPICS` filters on `e.listener_id` and `VISIBLE_RAW_ITEM`. A hidden heard item gives
  null and does not fall back to the canonical item. `load_segments_many` has no listener filter, but
  its callers pass ids already scoped to the listener, and the list returns no titles from it.
- EI-8: the new log line is a fixed string, with no title, topic or traceback.
- EI-10: no migration, dependency or setting.
- EI-11: an unreadable file gives null sections in the list, the detail and both player pages. The
  spoken label is unchanged, and `load_segments`, which publishing uses, returns the same rows.
- EI-1, EI-2, EI-3, EI-9: not touched; no new provider call.
Production fit: the list makes 3 queries for 1 or 50 episodes. The segments query is served by
`UNIQUE (episode_id, position)` and does not load script text. Nothing is needed after merge.

For the orchestrator:
- Please file a story for the existing EI-4 gap both reports mention; I confirmed it by reading, not
  by a test. When `segments.item_id` is null, `publish._SEGMENTS` (chapter titles) and
  `episodes._RATED_SEGMENTS` (source title and URL) use the canonical item without
  `VISIBLE_RAW_ITEM`. If that item is another listener's newsletter, its headline could show. This
  change neither adds nor widens it.
- `docs/specs/api.md` is changed but is not in the implementer's file list. The text is correct (it
  also adds the missing `why`). If that edit was not yours, the implementer wrote outside its role.
