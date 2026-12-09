# EAR-B32-ci review report

Verdict: PASS
Summary: Test-only fix. test_a_single_primary_is_reported_in_todays_short_form now pins the primary's
started_at to STARTED (2026-01-01) before check(at("2026-12-03T11:30")). The diagnosis is right, the
test is now deterministic, and no assertion was removed or loosened. src/ is untouched.

Diagnosis checked:
- migrations/versions/0023_listener_start.py adds `started_at timestamptz DEFAULT now()`, so on a
  fresh CI database the primary (inserted by 0017) gets the migration time. On 2026-12-04 07:54 UTC
  that is after 05:00 ET on the 3rd, and delivery.missed_listeners (delivery.py:197,
  `started.started_at >= five`) skips it by design. That matches the ValueError at line 725.
- The test's only real-clock input was that column. check_tick passes the injected `now` through,
  and _status reads a fixed date. With STARTED pinned the result no longer depends on the date.
- Not weakened: the exact-string assertion and the single-push unpack `(push,) =` are unchanged.
- Other check tests in the file run at 13:30 to 16:30 UTC (08:30 to 11:30 ET), outside the primary's
  06:00 to 07:00 window, so the primary's started_at is never compared. Their own listeners come from
  zoned(started=STARTED) or an explicit at(...). I agree that no other test needed fixing.

Production (does missed_listeners leave out a real primary?):
- No, apart from one edge on the day of the merge. 0023 is not on main yet (da773d7 is only on
  loop/public), so production's primary takes started_at = the time the migration runs at deploy.
  After that day the value is in the past, and the primary is named as it should be. No code
  path sets the primary's started_at back to NULL or forward: onboarding only updates
  `WHERE started_at IS NULL`, and accounts.py inserts new ids with NULL.

Findings:
- [Note] migrations/versions/0023_listener_start.py:25 with delivery.py:197 and guards.py:115: on
  the merge day only, if the deploy lands between 05:00 and 07:00 ET (tick check), or after that
  day's morning_runs.started_at (flag-off check_published, _JOINED_AFTER_RUN), the primary is
  treated as "started after 05:00" and a missed episode that day is not alerted. Publishing is not
  affected, so EI-11 holds. This is outside the scope of this test-only fix.
- [Note] tests/test_delivery_tick.py:725: the comment says "when the database is made". Strictly,
  the value is taken when migration 0023 runs. The meaning is clear enough.

Invariants checked: EI-3 (no provider calls added), EI-10 (no migration), EI-11 (no behaviour
change) all hold.
For the orchestrator: consider adding to docs/checklists/after-merge.md ("Before or at merge") that
Peter should not merge loop/public between 05:00 and 07:00 ET on the day 0023 first deploys. The
alternative is a follow-up story that backdates the primary's started_at in a new additive migration
(for example, `UPDATE listeners SET started_at = '2000-01-01' WHERE id = 1 AND started_at >= <0023
time>`). That is Peter's call, since it touches production data.
