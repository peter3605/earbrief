# EAR-61b implementation report

Status: DONE (fix round 2)
Summary: In how_it_works.html the "Script, then check it" stage now says code uses a fixed opening when the open fails its check, and a fixed opening and sign-off when the line-up changes and the model cannot reword them. This matches the spec and `script._checked_open`.

Files changed:
- src/earbrief/web/templates/how_it_works.html (changed): script-stage fallback sentence split into two cases

Done when:
- All tests in tests/test_public_site_claims.py pass, including the tester's new sign-off test: `scripts/test.sh tests/test_public_site_claims.py`, 24 passed, last line `== all checks passed`.

Tests: scripts/test.sh full run passed (last line below)
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none

Last line of the final full run (scripts/test.sh, no arguments, exit 0): == all checks passed
