# EAR-54 implementation report

Status: DONE
Summary: Accounts with emailed single-use sign-in links and a 30-day session cookie, built to
docs/specs/accounts.md: migration 0022, `accounts.py`, `mailer.py`, the five web routes behind a
"sign-in is on" rule, one `current_user` dependency, `admin add-user`, and the README part.
With the mail settings unset nothing else changes.

Files changed:
- migrations/versions/0022_accounts.py (new): users, signin_links, sessions, rate_events and indexes; downgrade drops them
- src/earbrief/accounts.py (new): service functions, SessionUser, AccountError (+ `find_user_id`, see Deviations)
- src/earbrief/mailer.py (new): Mailer, SmtpMailer, FakeMailer, MailError, from_env
- src/earbrief/web/app.py (changed): WebConfig.mailer and signin_on, routes, cookie, current_user
- src/earbrief/web/templates/ (new): _account_base, signin, signin_sent, signin_confirm, signin_notice (429/400/404/closed), account
- src/earbrief/admin.py (changed): `add-user`
- tests/test_accounts.py (new); tests/test_admin.py (changed: add-user tests appended)
- README.md (changed): "Accounts and sign-in" bullet and five settings rows

Done when:
- Migration upgrade/downgrade over rows: test_migration_0022_upgrades_and_downgrades_over_existing_rows
- Email check at the database: test_the_users_email_check_refuses_mixed_case_and_spaces
- One mail, link form, hash stored: test_signin_mails_one_link_and_stores_only_its_hash
- Same 200 page for unknown/waitlisted/deleted: test_unknown_waitlisted_and_deleted_get_the_same_page_and_no_mail
- GET confirm does not spend: test_get_confirm_does_not_use_the_link
- 303 and cookie attributes: test_confirm_sets_the_session_cookie_and_redirects_to_account
- Used / 15m01s / random get 400, no cookie: test_a_used_an_old_and_a_random_token_get_400_and_no_cookie
- Race: test_consume_link_is_one_conditional_update_returning (one statement, UPDATE ... RETURNING); no two-connection test
- /account escaped email and 404s: test_account_shows_the_escaped_email_and_404s_without_a_session
- Renewal: test_sessions_store_a_hash_renew_after_an_hour_and_end, test_a_session_renewed_on_use_gets_its_cookie_set_again
- Rate limits: test_the_sixth_signin_for_one_email_in_an_hour_gets_429_and_no_mail, test_the_21st_signin_from_one_address_gets_429
- Non-normalizing email 400: test_an_email_that_does_not_normalize_gets_400
- Off when a setting is unset: test_with_a_setting_unset_signin_is_not_open_and_the_other_routes_404 (3 settings); existing web tests pass unchanged
- Cookie opens no token route: test_a_session_cookie_alone_opens_none_of_the_token_routes
- No log holds email/token/hash: test_no_log_record_in_a_signin_flow_holds_the_email_token_or_hash
- MailError: test_a_mail_error_still_gives_the_page_and_logs_the_user_id
- SmtpMailer: test_smtp_mailer_starts_tls_logs_in_and_sends, test_smtp_mailer_wraps_failures_without_the_server_text
- from_env: test_from_env_needs_all_four_settings_and_defaults_the_port
- add-user: test_add_user_* in tests/test_admin.py
- README: updated
- scripts/test.sh: last line `== all checks passed`

Tests: scripts/test.sh, all passed, 0 skipped, 0 failed (the full run's pytest summary line was cut off by `| tail`; the suite exited 0 and node ran 15 passing; the new 47 tests passed in a narrow run)
Migrations: 0022: adds users, signin_links, sessions, rate_events; downgrade tested
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief:
- Added `accounts.find_user_id(conn, email)` so a MailError log line can name the user id (request_signin returns only the token).
- No `.env.example` exists, so nothing was added there.
- The race is shown by the single-statement test, not by two connections (allowed by the brief).
- The log test silences httpx's client-side "HTTP Request" logger, which prints the test client's own URL; the server's lines are what is checked.
Questions for the orchestrator: none

## Fix round 1

Fixed the tester's NUL bug: `accounts.normalize_email` (src/earbrief/accounts.py) now also returns None for any control character (Unicode category Cc, NUL included), so `POST /signin` answers 400 and `add-user` exits 2. Added `import unicodedata`. Engine `hide_parameters` left unchanged, as instructed. No tests changed.

Both previously failing tests in tests/test_accounts_probes.py now pass.

Last line of final scripts/test.sh run: `== all checks passed`

## Fix round 2

Status: DONE

- Mail after commit: `POST /signin` now builds the link and body and looks up the user id while the
  transaction is open, then queues `_send_link` as a `BackgroundTasks` task. `Tx` is function-scoped,
  so the commit comes first. Every path returns the same page with no SMTP wait. A `MailError` is
  logged as before. Test: `test_the_link_is_mailed_after_the_commit` (events == commit, send).
- `hide_parameters=True` on the web engine (app.py) and the admin engine (admin.py). Tests:
  `test_the_web_engine_hides_statement_parameters`; `test_the_admin_engine_hides_statement_parameters`
  (monkeypatches `admin.create_engine` to record kwargs, so no connection).
- `allow` now deletes expired rows for every key in its scope. Test:
  `test_allow_deletes_expired_events_for_every_key_in_its_scope`.
- README: accounts bullet moved below the `GET /` sample bullet's `uv run pytest tests/test_sample.py` line.
- Test expectation changed: `test_allow_counts_per_key_inside_the_window` final row count 2 -> 1,
  because the per-scope cleanup (spec) now also deletes the other key's expired event.
- Deviations: none. Migrations: none. Paid calls: none.

Final `scripts/test.sh` last line: `== all checks passed`
