# EAR-B32-ci implementation report

Status: DONE
Summary: The failing test depended on the real clock through the primary's `started_at`. It now pins that value. This was a test-only fix.

Cause (confirmed): `listeners.started_at` is added by migration 0023 with `DEFAULT now()`. On a fresh CI database the primary row (id PRIMARY) therefore gets started_at = the real date. On 2026-12-04 that is after 05:00 local on 2026-12-03, so `check_tick` skipped the primary, as the code is designed to do for a listener who started after 05:00. Locally the loop DB's row was older, so the test passed there. Production primary has a fixed old started_at, so the code is correct and unchanged.

Files changed:
- tests/test_delivery_tick.py (changed): test_a_single_primary_is_reported_in_todays_short_form now sets the primary's started_at to STARTED (2026-01-01) before checking. Assertion unchanged.

Other tests mixing a fixed `at(...)` with real-clock seeding: none found. The other `check(...)` tests create listeners through `zoned()`, which seeds `started=STARTED`. The `due()` tests don't read started_at for the primary. test_delivery_tick_probes.py has none. The unreachable-DB test doesn't touch the row.

Done when:
- Passes whatever the real date is: the seeded value is now the fixed constant STARTED, so the real date no longer matters. I did not shift the clock.
- scripts/test.sh passes. Last line: `== all checks passed`

Tests: scripts/test.sh, 2026 passed, 0 skipped (27 deselected), 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none
