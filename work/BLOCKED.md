# Blocked and needs Peter

The orchestrator adds entries; Peter answers them in place (`Answer (date): ...`). An answered entry
is a decision; the orchestrator does not reopen it.

## Needs Peter

### EAR-39: a test that cannot fail (2026-12-01)
`tests/test_candidates.py::test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap`
passes even against broken code (only two Formula 1 stories picked against a cap of three). The tester
added `test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap`, which does
cover the case. Fixing or deleting the weak one is a test change, so it is yours. Kept as is.

### Permission guard refusals (2026-12-01)
- Reading saved tool-output files under `~/.claude/projects/.../tool-results/` was refused; I read the repo files instead.
- The EAR-39 tester's `rm -rf` of scratchpad directories was refused; mutant copies remain in the session scratchpad (`.../scratchpad/mut`). Harmless.

## Blocked tasks

## Answered
