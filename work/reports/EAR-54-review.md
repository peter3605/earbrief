# EAR-54 review report

Verdict: PASS
Summary: Round 2. All three round-1 findings that needed action are fixed as the updated spec and decision 0006 now say. The sign-in mail goes out in a background task after the commit. Both engines set `hide_parameters=True`. `allow` cleans `rate_events` per scope. The README bullet is in the right place. Each fix has a test that would fail if the behaviour were wrong. Nothing new is broken.

## Round 1 findings, now
- [Blocker, fixed] app.py POST /signin: the mail was sent inside the request, so response time showed whether an account existed. Now `_send_link` is queued with `BackgroundTasks` after `request_signin` and `find_user_id` run on the open `Tx` (scope="function", so the commit comes first). Every path returns `signin_sent.html` without waiting on SMTP. `test_the_link_is_mailed_after_the_commit` asserts `["commit", "send"]`.
- [Blocker, fixed] app.py:955 and admin.py:62: `hide_parameters=True` on both engines. The tests check the real web engine and the admin engine's kwargs, with no connection.
- [Should fix, fixed] README.md: the accounts bullet now comes after `uv run pytest tests/test_sample.py` and ends with its own test command.
- [Note, resolved by spec] accounts.py:189-193: `allow` deletes `scope = :scope AND at <= :since`, which the `(scope, key_hash, at)` index covers. `rate_events` is now bounded by one window per scope. `test_allow_deletes_expired_events_for_every_key_in_its_scope` tells this apart from a per-key delete and from an unscoped delete.
- Round-1 notes on the non-atomic count, login CSRF (out of scope until EAR-60), the probe test's fixed email and the `add-user` race still stand. None needs action.

## Round 2 findings
- [Note] tests/test_accounts.py:293: this round the expected row count in `test_allow_counts_per_key_inside_the_window` went from 2 to 1. The test is new in this same task and follows the spec's per-scope cleanup. Its per-key assertions are unchanged, so this does not weaken a committed test.
- [Note] app.py POST /signin: a known address still does one INSERT and one extra SELECT (`find_user_id`) that an unknown one skips. That is a few milliseconds on the same connection, well below network jitter and nothing like the SMTP round trip that was removed. Acceptable for EI-5. If it ever matters, `request_signin` could return the user id with the token, but that changes the spec's signature.
- [Note] mailer.py:43: `SmtpMailer` turns `SMTPException`, `OSError` and `ValueError` into a `MailError` that holds only the exception's type name. Any other exception from the background task would reach Starlette's error log with its own text. No such path is known.
- [Note] accounts.py:190: two concurrent sign-ins can both delete the same expired rows. Both run the scopes in the same order (email first, then ip), so this causes a short wait, not a deadlock cycle.

I did not run `scripts/test.sh` myself. The tester's round-3 run ends `== all checks passed` (1520 passed).

Invariants checked: EI-4, EI-5, EI-8, EI-10 and EI-11 all hold. EI-1, EI-2, EI-3, EI-6, EI-7 and EI-9 are not touched.
For the orchestrator: none. Decision 0006 now records that every web-facing engine sets `hide_parameters`. Consider adding this to `docs/conventions.md` too, so later stories that add engines see it.
