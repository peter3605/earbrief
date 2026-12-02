# EAR-62 test report

Status: PASS
Suite: scripts/test.sh, 1382 passed, 0 skipped, 0 failed (27 deselected by default markers; Worker 15/15). Last line: `== all checks passed`

Fix round 1 of this run (review CHANGES):
- Filter restore: proven. `test_the_access_log_filter_is_installed_by_the_entry_point` saves `list(access.filters)` before clearing and restores them in `finally`, the same way `test_the_web_entry_point_installs_the_filter_before_serving` does. The assertion (`installed`) is unchanged and still fails if `install_log_redaction` adds no `RedactSignature`. The other places that clear filters (`tests/test_access_log.py`) are restored by its autouse `restore_access_logger` fixture.
- "Last updated" date: privacy.html and terms.html both say "2 December 2026". The terms change is accepted. `test_the_legal_pages_are_public_drafts_with_a_fixed_date` still checks the fixed string on both routes, and no other "1 December" remains in `src/`.
- Suite run to completion: above.

Done when (no regression from the last round; all re-run and passing):
- /privacy and /terms: 200 with no credential, the draft notice and each claim. Proven by test_the_legal_pages_are_public_drafts_with_a_fixed_date, test_the_privacy_page_makes_each_required_claim (both split "openai not" phrases, the email qualifier and retention included), test_the_privacy_page_makes_the_remaining_required_claims, test_the_terms_page_makes_each_required_claim, test_the_legal_pages_need_no_credential_and_ignore_a_wrong_one, test_the_retention_section_states_no_period
- Contact unset (placeholder), set, and escaped: proven by test_the_contact_is_a_placeholder_unset_and_escaped_when_set, test_a_quote_in_the_contact_cannot_leave_the_href, test_no_default_contact_address_is_shipped_for_the_box
- Footer on all eight pages: proven by test_every_html_page_links_to_privacy_and_terms
- No listener data: proven by test_the_legal_pages_read_no_listener_data
- Open = disclosure + model open, or disclosure + template: proven by test_the_open_is_the_disclosure_then_the_models_open, test_a_failing_open_is_the_disclosure_then_the_template
- Disclosure once on rerun and on reframe: proven by test_a_rerun_of_the_same_date_has_the_disclosure_once, test_the_reframe_path_has_the_disclosure_once, test_a_rerun_with_a_failing_open_still_has_the_disclosure_once
- Not in the prompt or judge payload, and the regression test unchanged: proven by test_the_script_prompt_and_the_judge_payload_never_carry_the_disclosure; test_script_regression and the recorded replies are untouched
- README: routes, setting, and the disclosure line (points at tests/test_legal_pages.py, which exists)
- Existing tests pass. The src/ and tests/ diff stat vs HEAD is the same as last round. The only changed expectations are the disclosure prefix and the date.

Tests added: none this round (the existing tests cover the fix items)

Failures: none

Beyond the brief: the Caddy `Location` header leak is the orchestrator's apps-infra checklist item. It is outside the test suite and still needs Peter to apply it.
Notes: one suite run takes about 7 minutes (pytest 418 s).
