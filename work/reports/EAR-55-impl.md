# EAR-55 implementation report

Status: DONE
Summary: Waitlist, invites and the active-listener cap per docs/specs/waitlist.md. Migration 0023 adds
`listeners.started_at`; `all_listeners` skips unstarted ones. `accounts` gains join, lapse, slots,
invite_next, waitlist, topic_demand and activate; `/waitlist`, the admin section and `POST /admin/invite`
are on only when sign-in is on.

Files changed:
- migrations/versions/0023_listener_start.py (new): adds the column, default now(); downgrade drops it
- src/earbrief/listeners.py (changed): `all_listeners` filters `started_at IS NOT NULL`
- src/earbrief/accounts.py (changed): new functions; request_signin, resolve_session, consume_link use the live-invite rule; consume_link activates an invited user
- src/earbrief/web/app.py (changed): `MAX_ACTIVE_LISTENERS` on WebConfig, `/waitlist`, admin section, `/admin/invite`, index flag
- src/earbrief/web/templates/waitlist.html, waitlist_done.html (new); admin.html, index.html (changed)
- tests/test_waitlist.py (new): 52 tests; tests/test_accounts.py (changed, see below)
- README.md (changed): accounts bullet and settings table

Done when:
- Migration, unstarted skipped, morning run: test_migration_0023_*, test_a_listener_made_by_create_*, test_the_morning_run_makes_no_episode_for_an_unstarted_listener
- Topic filtering: test_joining_keeps_only_enabled_non_beta_topics_*
- Same page for every status, no mail: test_joining_gives_the_same_page_* (4 statuses), test_joining_twice_*
- 429/400/escaping: test_the_fourth_join_*, test_the_21st_join_*, test_a_bad_email_*, test_admin_shows_slots_demand_and_an_escaped_waitlist
- Sign-in off: test_with_sign_in_off_*, test_with_sign_in_on_the_index_*
- Cap: test_inviting_never_passes_the_cap_*, test_a_cap_of_zero_*
- Order: test_never_invited_come_first_*
- Invite mail and stored link: test_each_invited_user_gets_one_mail_*
- Activation: test_using_the_invite_link_activates_*, test_a_signin_link_activates_*, test_the_invite_link_after_*
- Lapse: test_an_invite_lapses_after_14_days_*, test_an_invite_still_works_at_13_days_23_hours, test_a_freed_slot_*
- Concurrency: test_two_invite_next_calls_at_once_never_pass_the_cap
- Admin and invite 400/404: test_admin_shows_*, test_invite_with_a_bad_n_*, test_invite_needs_the_admin_token
- MAX_ACTIVE_LISTENERS: test_max_active_listeners_from_env, test_a_cap_of_zero_through_the_route_*
- No sensitive log lines: test_no_log_line_holds_an_email_token_or_hash_*
- README: done

Tests: scripts/test.sh, 1572 passed, 0 skipped, 0 failed (27 deselected by the script). Last line: `== all checks passed`
Migrations: 0023: adds listeners.started_at timestamptz DEFAULT now(); downgrade drops it (tested)
Paid calls: none
Tests whose expected result changed: tests/test_accounts.py::test_a_session_ends_at_expiry_and_for_a_waitlisted_or_deleted_user: it set status 'invited' with no invited_at; an invited user now counts only while the invite is live, so the test sets invited_at.
Deviations from the brief:
- The admin GET only reads: it uses the computed lapse rule (waitlist, slots and `topic_demand(conn, now=...)` include lapsed invites) and does not call `lapse_invites`, because existing admin tests override only `get_conn`, so a write transaction there would hit the real engine. `lapse_invites` runs in `invite_next`. `topic_demand` gained an optional `now` keyword.
- `consume_link` returns the user's status from the same UPDATE and calls `activate` only for invited users, keeping the existing one-statement test for active users.
- The mail helper `_send_link` now takes a subject; its log line reads "mail not sent" instead of "sign-in mail not sent".
Questions for the orchestrator: none

## Fix round 1

Status: DONE
Summary: /admin's waitlist is bounded, per the review's should-fix and the updated spec.

Files changed:
- src/earbrief/accounts.py (changed): `waitlist` takes a required `limit` keyword (LIMIT after the invite order); new `waitlist_count`; both share one `_WAITING` condition.
- src/earbrief/web/app.py (changed): `WAITLIST_SHOWN = 200`, passed to `waitlist`; `waiting` and `shown` added to the admin context.
- src/earbrief/web/templates/admin.html (changed): heading "Waiting (N)" from the count, plus "showing the first 200" when N is larger.
- tests/test_waitlist.py (changed): `test_waitlist_is_bounded_but_counted_in_full` (limit 2, three waiting: first two in invite order, count 3).

Tests: scripts/test.sh, 1578 passed, 0 skipped, 0 failed (27 deselected)
Last line of the final run: `== all checks passed`
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none (the review's other notes were left as the orchestrator's to settle)
