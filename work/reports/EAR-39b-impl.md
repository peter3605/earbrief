# EAR-39b implementation report

Status: DONE
Summary: Deleted `test_a_pick_displaced_by_exploration_does_not_make_a_later_story_source_cap` from `tests/test_candidates.py` (approved by Peter). Removed the extra blank line it left. No other references existed outside `work/`.

Files changed:
- tests/test_candidates.py (changed): weak test removed, spacing per ruff format

Done when:
- Weak test gone: grep found no other reference outside work/
- `test_a_capped_source_pick_displaced_by_exploration_is_not_selected_not_source_cap` unchanged: not touched, passes in the suite
- scripts/test.sh passes: last line `== all checks passed`

Tests: scripts/test.sh, all checks passed (one test fewer than before)
Migrations: none
Paid calls: none
Tests whose expected result changed: none (one test deleted, as the brief says)
Deviations from the brief: none
Questions for the orchestrator: none
