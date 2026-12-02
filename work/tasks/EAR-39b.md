# EAR-39b: Remove the test that cannot fail from EAR-39's candidate log tests

Story: https://www.notion.so/42a074d920fe8121879ff31923ffb2a2
Depends on: none (from EAR-39's review; Peter approved deleting the test on 2026-12-01)

## Goal
Delete one weak test from `tests/test_candidates.py`. It passes even against broken code: only two
Formula 1 stories are picked, against a source cap of three, so the cap is never reached.

## Context to read
- `tests/test_candidates.py`:
  - `test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap` (about line 233):
    the test to delete.
  - `test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap` (about
    line 682): the test that already covers the case properly. Leave it as it is.
- `docs/conventions.md`, the test rules.

## What to build
- Delete the weak test function, and only it. Nothing else in the file changes, apart from
  removing blank lines so the spacing stays as ruff format wants it.
- If anything else references the deleted test by name (README, docs, other tests), remove that
  reference too. `grep -rn test_a_pick_displaced_by_exploration` finds them. Do not touch
  `work/`.

## Out of scope
- Any other test, and any change to `src/`.

## Done when
- [ ] `tests/test_candidates.py` no longer has
      `test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap`.
- [ ] `test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap` is
      unchanged and passes.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
None.

## Paid calls
None.

## Invariants
None touched. The case stays covered by the stronger test. Deleting this test was approved by Peter
(the "Needs Peter" rule on deleting tests).
