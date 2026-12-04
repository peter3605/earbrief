# EAR-B32a test report

Status: PASS
Suite: scripts/test.sh, 1943 passed, 0 skipped, 0 failed (27 deselected: live `script_regression`); Worker 15/15. Last line: `== all checks passed`

Done when:
- Migration 0028 adds `listeners.time_zone`, default ET, existing rows ET: proven by test_migration_0028_adds_the_column_and_existing_rows_get_et (downgrade then upgrade over rows incl. the primary).
- Onboarding select, labelled, ET preselected, browser script: test_the_about_step_has_a_labelled_select_with_et_selected_and_the_script. Saves the zone: test_posting_a_zone_saves_it. Missing field saves ET: test_a_missing_field_saves_et, plus my test_onboarding_missing_field_after_a_rejected_zone_saves_et (pre-sets Asia/Tokyo so "saves ET" differs from "saves nothing"). Invalid (incl. "", `../../etc`, `<script>`, `US/Pacific`) re-renders 400, keeps fields, saves nothing, listener not started: test_an_invalid_zone_re_renders_and_saves_nothing, test_onboarding_empty_zone_is_400_and_starts_nothing.
- `/account/topics` shows the zone; POST saves valid, rejects invalid: test_topics_page_shows_the_current_zone_and_saves_a_change, test_an_invalid_zone_is_400_and_saves_nothing (6 bad values incl. ""), test_account_empty_zone_is_400_and_missing_saves_et. Behaves like siblings when signed out, deleted, sign-in off, no listener, unstarted, foreign Origin: test_time_zones_probes.py (below) plus test_signed_out_is_404_and_foreign_origin_403.
- EI-4, one listener's change never touches another's: test_one_listeners_change_never_touches_anothers, test_set_and_read_a_zone_by_listener.
- EAR-57 structure, contrast and width: test_web_layout.py / test_web_layout_probes.py render account_topics and onboarding_about through the real app (the new forms included), passing.
- README updated: seen in the diff (onboarding section; account change on `/account/topics`; nothing schedules until EAR-B32b).
- scripts/test.sh passes: see Suite.

Tests added:
- tests/test_time_zones_probes.py: POST /account/time-zone with sign-in off (404, nothing saved; uses `build` only, so no `ada` name clash), signed out and a bogus session cookie (404), a user with no listener (404), an unstarted listener (303 to onboarding), the old session after account deletion (404); foreign and `null` Origin 403 with nothing saved, site Origin and no Origin 303 and saved; empty `time_zone` on account 400 and keeps the old zone, absent field on account saves ET; empty zone on onboarding 400 and listener stays unstarted; missing field on onboarding overwrites a non-default zone with ET.

Failures: none

Beyond the brief:
- "CSRF token" in this app is the same-origin `Origin` check (decision 0012), not a token: a POST with no `Origin` is accepted, as on every sibling route. Not a defect of this task; noted so the term is not misread. Low.
- The account form with no `time_zone` field resets the zone to ET (303). The spec defines "missing means ET" only for onboarding; for an account POST it is harmless (only an old or hand-made form omits it) but arguably should be a 400. Low.

Notes: the full suite takes about 23 minutes; pytest runs `-q`, so the log has no per-test lines.
