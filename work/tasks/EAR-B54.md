# EAR-B54: Never show a private headline for a segment with no item

Story: https://app.notion.com/p/442074d920fe8112ae69e581580da0ba
Depends on: none

## Goal
A segment whose `item_id` is null can no longer show a headline, source or link its listener may not
see. It says "Story N" instead.

## Context to read
- `docs/specs/private-items.md`, "After selection": the contract, including the EAR-B54 bullet.
- `src/earbrief/script.py` near 627 (`VISIBLE_RAW_ITEM`); `why.py` and `episodes._SECTION_TOPICS`
  already apply it.
- The queries to change: `publish._SEGMENTS`, `episodes._RATED_SEGMENTS`, `web/app.py` `_STORIES` and
  `_SEGMENT_STORIES`, `profile._RATINGS`. Then every reader of their rows, including
  `web/app.py` `build_feed`/`_description`, `build_chapters`, the feedback and admin templates, the
  player's template, and `episodes.episode_segments`.
- `publish._chapter_title` and `publish.chapters`: "Story N" already exists there; reuse its numbering.
- `tests/test_primary_only.py`, `tests/test_why.py`, `tests/test_sections.py`: fixtures to follow.

## What to build
- What the spec bullet says. Use a LEFT JOIN or a CASE so that no row is lost.
- One helper for the "Story N" words, used by the chapter title, the show notes, the feedback page and
  the admin page.
- Show notes with a hidden item: `3. Story 3`, with no link and no dash. The feedback and admin pages:
  the words without a link.
- `episode_segments`: `source` is None for a hidden item (the API already allows null).
- README: the sentence about what a listener sees for such a segment, where private items are
  described.

If this fails: `load_segments` runs in publish, in the morning run. A visible item gives the same row
as today, and the primary's chapters must be byte-identical (test).

## Out of scope
- A backfill, a migration, `preferences._KNOWN_TOPICS`, `candidates.py`.
- Any restyling; the page stories come next.

## Done when
- [ ] For a segment with no `item_id` whose canonical item is (a) another listener's newsletter,
      (b) from a `primary_only` source with a non-primary listener: the chapter title is "Story N"
      in the chapters JSON, the player page and the API; no headline, source title or link appears in the
      feed's show notes, the feedback page, `/listen`, `/account`'s player or the API. Tests assert
      the private headline and URL are absent from each whole response.
- [ ] The admin page does the same for listener 1's episode when the item is another listener's.
- [ ] N is the same number in chapters, show notes and feedback, with a hidden story in the middle.
- [ ] The segment, its chapter times and its thumb are kept, it can still be rated, and the profile
      still counts the signal, with no topic.
- [ ] Listener 1's episode with null `item_id`s, including their own newsletter and a `primary_only`
      source, gives the same output as before in all of these places.
- [ ] A test fails if a query in `src/` uses `COALESCE(<x>.item_id, st.canonical_item_id)` without
      the visibility rule.
- [ ] README updated. The narrowed suite passes: the new tests and the publish, feed, chapters,
      feedback, listen, episodes API, profile, why, sections and primary-only tests.

## Running the checks
`caffeinate -i scripts/test.sh <one to three files>`, foreground, timeout 600000 ms, one run at a
time. `FRESH_DB=1` in front clears rows left by a killed run. Add each new test file's measured time
to `tests/durations.json`, then run `tests/test_shards.py`.

## After merge (Peter)
None.

## Paid calls
None.

## Invariants
- EI-4: the point of the task. EI-8: no log line carries a title or url.
- EI-6, EI-11: publishing and the primary's output do not change.
