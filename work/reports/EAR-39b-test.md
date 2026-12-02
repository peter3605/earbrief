# EAR-39b test report

Status: PASS
Suite: scripts/test.sh, 1301 passed, 0 skipped, 0 failed (27 deselected by the suite's own config; email Worker "skipped 0")
Last line: `== all checks passed`

Done when:
- `test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap` gone: proven by
  `git diff HEAD -- tests/test_candidates.py`, a pure 11-line deletion of exactly that function and
  one of the two blank lines after it. `grep -rn test_a_pick_displaced_by_exploration` outside `work/`
  and `.git/` finds nothing.
- `test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap` unchanged and
  passes: the diff does not touch it (now at line 671). It has no marker that deselects it, so it
  ran in the full suite above. It still covers the deleted test's case with the cap actually reached
  (asserts 3 Formula 1 picks without exploration, then that the displaced pick and story 30 are
  NOT_SELECTED).
- scripts/test.sh passes: ruff check, ruff format, alembic, pytest and the email Worker all passed;
  last line `== all checks passed`.

Tests added:
- none (the task is a deletion that Peter approved; nothing new to prove)

Failures:
- none

Beyond the brief: none
Notes: the pytest step took about 7 minutes. The uncommitted changes to work/PLAN.md and
work/STATE.md belong to the orchestrator and are outside this check.
