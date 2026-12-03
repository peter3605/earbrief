# EAR-55 test report

Status: PASS
Suite: scripts/test.sh, 1581 passed, 0 skipped, 0 failed (27 deselected by the script). Last line: `== all checks passed`

Done when:
- Migration 0023, unstarted skipped, morning run: test_migration_0023_*, test_a_listener_made_by_create_*, test_the_morning_run_makes_no_episode_for_an_unstarted_listener, test_the_real_morning_run_skips_an_activated_listener_and_runs_the_primary
- Topic filtering: test_joining_keeps_only_enabled_non_beta_topics_once_in_catalog_order
- Same 200 page for all statuses, row unchanged, no mail: test_joining_gives_the_same_page_*[4 statuses], test_joining_twice_keeps_the_first_topics
- 429 / 400 / escaping: test_the_fourth_join_*, test_the_21st_join_*, test_a_bad_email_gets_400_*, test_script_and_quotes_are_escaped_on_the_waitlist_and_admin_pages
- Sign-in off (EI-11): test_with_sign_in_off_there_is_no_waitlist_no_invite_and_no_link; full suite passes
- Cap: test_inviting_never_passes_the_cap_and_a_second_invite_says_so, test_slots_ignore_an_add_listener_listener_and_an_admin_without_one
- Invite order: test_never_invited_come_first_oldest_first_then_the_lapsed
- Invite mail and stored link: test_each_invited_user_gets_one_mail_after_the_commit_with_a_working_link
- Activation: test_using_the_invite_link_activates_*, test_a_signin_link_activates_*, test_the_invite_link_after_a_signin_activation_*, test_an_invite_link_works_once
- Lapse: test_an_invite_lapses_after_14_days_and_one_second, test_an_invite_still_works_at_13_days_23_hours, test_a_freed_slot_can_be_invited_again
- Two invite_next calls at once: test_two_invite_next_calls_at_once_never_pass_the_cap
- Admin section, bad n 400, wrong token 404: test_admin_shows_*, test_invite_with_a_bad_n_*, test_invite_needs_the_admin_token
- MAX_ACTIVE_LISTENERS: test_max_active_listeners_from_env, test_a_cap_of_zero_*
- No sensitive log lines: test_no_log_line_holds_an_email_token_or_hash_through_join_invite_and_activation
- README: accounts bullet and settings row present
- Changes (bounded admin waitlist): test_waitlist_is_bounded_but_counted_in_full proves `waitlist(limit)` and `waitlist_count` only at function level; it never touches the route or the template. Round 2 adds route tests (below) that fail if the route drops `limit=WAITLIST_SHOWN`, if the heading uses the shown rows instead of the count, or if "showing the first 200" appears at N <= 200 or is missing at N > 200.

Tests added (round 2, tests/test_waitlist_probes.py):
- test_admin_shows_the_first_200_and_counts_everyone_waiting: 201 waitlisted + a lapsed invite + a live invite + an active user; page has "Waiting (202)", "showing the first 200", exactly w0000..w0199 in invite order, and not the 201st, the lapsed (last in order), the live invite or the active user
- test_admin_says_nothing_about_a_limit_at_exactly_200: "Waiting (200)", all 200 shown, no "showing the first"
- test_admin_with_no_one_waiting_shows_zero: "Waiting (0)", "No one is waiting.", no limit line
- Round 1 probes (5 tests) unchanged

Failures: none

Beyond the brief:
- Low (unchanged): downgrade then upgrade of 0023 marks activation-made listeners started; `/admin?t=..&invited=abc` gets 422; the "cap stopped the rest" flag reads `free` before the advisory lock, so it can be wrong under two racing admins (the cap holds).
Notes: before the full run I ran `pytest tests/test_waitlist_probes.py` once directly to check the new tests (8 passed); the result above is from scripts/test.sh only. Full suite takes about 7 minutes.
