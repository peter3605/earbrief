# EAR-57b implementation report

Status: DONE
Summary: Chart tokens in `.page--metrics` raised to 3:1 in light and dark, every metrics `<svg role="img">` has an `aria-label`, and the waitlist action header has hidden text. Three new tests cover them.

Files changed:
- src/earbrief/web/static/earbrief.css (changed): light `--series-2` #dd5f1c, `--good` #08961f, `--serious` #d0642c, `--none` #868686; dark `--none` #767676
- src/earbrief/web/templates/metrics.html (changed): `bar_chart` macro takes a `name` and emits `aria-label`; the publishing and crossover SVGs get `aria-label`. No numbers in the names, no new ids.
- src/earbrief/web/templates/admin.html (changed): empty `<th>` now holds `<span class="visually-hidden">Action</span>` (existing class)
- tests/test_web_layout.py (changed): `test_metrics_chart_marks_reach_3_to_1`, `test_metrics_svgs_have_names_and_ids_are_unique`, `test_admin_waitlist_table_has_no_empty_header`

Done when:
- 3:1 token check (light and dark, vs --bg and --surface; fails if an unchecked mark token is added): `test_metrics_chart_marks_reach_3_to_1`
- svg names and unique ids: `test_metrics_svgs_have_names_and_ids_are_unique` (uses the seeded rendered page, requires >= 8 charts)
- no empty th: `test_admin_waitlist_table_has_no_empty_header`
- existing layout and contrast tests unchanged: `scripts/test.sh tests/test_web_layout.py` gave 35 passed, last line `== all checks passed`
- `scripts/test.sh` passes: full run with no arguments, last line `== all checks passed`

Tests: scripts/test.sh (full, no arguments), exit 0, last line `== all checks passed`; targeted file run 35 passed, 0 skipped, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: the new test for `/admin` uses the `pages` fixture (render-pages seeded data), not a separate TestClient. It asserts on "Waiting list" because the seed invites the first waiter. It cannot name a specific email.
Questions for the orchestrator: none
