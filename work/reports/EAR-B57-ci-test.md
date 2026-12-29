# EAR-B57-ci test report

Status: PASS
Suite: scripts/test.sh with the brief's five paths (narrowed, rule 14; not the full suite):
290 passed, 0 skipped, 0 failed. Last line: `== all checks passed`
Neighbours: scripts/test.sh with test_web_layout_probes, test_remaining_pages_probes,
test_import_transactions_probes, test_your_mix_probes, test_same_origin, test_account_pages and
test_cold_start: 362 passed, 0 skipped, 0 failed. Last line: `== all checks passed`

Done when:
- Status test passes unchanged: proven by
  test_each_page_is_rendered_with_its_intended_status_and_content (not in the diff). I rendered with
  the override disabled in memory: `account_mix_imported` was 404; with it, 200.
- The import page is the success page: proven by
  test_the_imported_page_is_the_import_s_success_page. "Imported." is absent without the override.
- No rows left behind: proven by test_render_script_leaves_the_database_unchanged (row counts) and
  the new test below (row contents)
- Narrowed run ends `== all checks passed`: seen, above

Other overrides (item 2): "none" is right. `no_feed` copies all the overrides; `off` only GETs `/`
and `/signin`. Tests that post to `/account/mix/shows` use `OSite`, which has the override, or the
real engine on purpose. `client_for` in test_cold_start.py lacks it, but only posts to `/setup`.

Tests added:
- tests/test_web_layout_probes.py: test_the_rendered_import_changes_no_existing_row compares a digest
  of every table before and after. The existing test only counts rows in most tables, so it would
  miss an updated one. The digest does change when a `listeners` row is updated (checked, rolled back).

Failures: none
Beyond the brief: none
Notes: the loop database held only one `listeners` row (and alembic_version) when I checked, so today
the new test mostly guards against added rows and changes to that listener. The full suite was not
run; CI on the pushed commit has to stand in for it.
