# EAR-47c implementation report

Status: DONE
Summary: The box compose file now sets GLOBAL_DAILY_SPEND_CENTS "300" in worker and tick. The old "no page claims a cap" test is replaced by one that parses the YAML and requires a positive integer in both services. README updated.

Files changed:
- box/docker-compose.box.yml (changed): cap in worker and tick; stale "stays unset" comment replaced
- tests/test_public_site_claims.py (changed): spend-cap premise test replaced by test_the_box_sets_a_positive_global_daily_spend_cap (worker, tick)
- README.md (changed): settings row and EAR-47 section say the box sets 300 (Peter, 2026-12-10)

Done when:
- worker and tick set "300", env equality holds: tests/test_delivery_tick.py
- test fails if cap removed: test_the_box_sets_a_positive_global_daily_spend_cap
- README says the box sets 300: both places edited
- Narrowed run passes: last line "== all checks passed"

Tests: scripts/test.sh (public_site_claims, delivery_tick, deploy_box, legal_pages, run), 185 passed, 0 skipped, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed: test_no_page_claims_a_global_spend_cap_while_the_box_sets_none: replaced per the brief (Peter's decision)
Deviations from the brief: none
Questions for the orchestrator: none
