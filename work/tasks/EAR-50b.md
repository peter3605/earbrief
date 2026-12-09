# EAR-50b: Take a non-owner's story recency and vector from the items they can see

Story: none on the board yet (split from EAR-50's review; "Needs Peter" asks to groom it)
Depends on: EAR-50

## Goal
For a listener who can't see a story's private newsletter, the story's recency, window membership
and vector come only from items they can see, so a newsletter can't keep a story in their episode
window, raise its recency or bring back a follow-up they already heard.

## Context to read
- `docs/specs/private-items.md`, "A story as listener L sees it": the `last_seen_at` and
  `embedding` bullets and the paragraph after the list are new; follow them exactly.
- `work/reports/EAR-50-review.md`, the Should-fix: the reviewer's suggested fix and tests.
- `src/earbrief/script.py`: `_as_listener_sees`, `_VISIBLE_MEMBERS`, `load_candidates`,
  `load_stories`, `window`; `src/earbrief/eligibility.py` `is_parent_story_update`;
  `src/earbrief/rank.py` (recency, similarity, redundancy).
- `tests/test_private_items.py`: the existing tests and fixtures to extend.

## What to build
- For a story with a member hidden from the listener: `last_seen_at` = the latest `seen_at` over
  the visible members; `embedding` = the representative item's vector.
- `load_candidates` leaves such a story out when its new `last_seen_at` is before the window's
  start. `load_stories` does not filter by window (as today).
- No change for stories with nothing hidden from the listener, so the primary is unchanged.

## Out of scope
- Anything else in rank, eligibility or clustering; the stored story columns; any setting.

## Done when
- [ ] A feed item 3 days old plus a newsletter today in one story: a candidate for the primary,
      not for listener 2; test.
- [ ] A follow-up listener 2 heard yesterday, whose only new member today is a newsletter: listener
      2's candidate has the old `last_seen_at` and is excluded as `recently_aired` (or whatever
      outcome today's rules give a follow-up with no new reporting; name it in the test); the
      primary's is the same as today; test.
- [ ] Listener 2's candidate for a story whose canonical item is a newsletter has the visible
      representative's embedding; test.
- [ ] The primary's candidates are unchanged on a pool with email items
      (`test_the_primarys_candidates_equal_the_stored_columns` still passes, unchanged).
- [ ] Existing tests pass with no expected value changed; `scripts/test.sh` passes.

## After merge (Peter)
none

## Paid calls
none

## Invariants
- EI-1: thresholds unchanged; for a non-owner, stories can only drop out.
- EI-4: a non-owner's selection inputs come only from items visible to them.
- EI-6: same date, same inputs, same values.
- EI-11: no new setting; the primary's path is unchanged.
