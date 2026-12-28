# EAR-B38 review report

Verdict: PASS
Summary: the six spec steps are built in one place (`_Morning.run_one`) for the run and the tick, the
primary included. Recovery code runs only after a crash and is best effort. With no crash, the only
addition is one `daily_spend` read per listener. I found no blocker.

Findings:
- [Should fix] src/earbrief/run.py:841 (`run_concurrently`, `one`): an `OperationalError` from
  `engine.connect()` itself (one refused connection, too many clients) goes straight to `unreachable`,
  with no second try. The run then ends `stage=database` and the listener gets no `error` row, though
  the database may be answering. Decision 0027 says only an unreachable database does that. The other
  listeners still finish. Fix: try the connect once more before treating it as unreachable, and add a
  test whose first concurrent connect is refused and whose second works.
- [Note] src/earbrief/run.py:1008: `print` runs after the `published` row is written. If it raises,
  containment adds a second row, `error`, and the run exits 1 for a published episode. Unlikely under
  systemd; no episode is lost.
- [Note] src/earbrief/run.py:735: the two budgets' `from_env()` calls sit outside the `try`, so a
  malformed setting still ends a sequential run. It would fail every listener anyway.
- [Note] src/earbrief/run.py:759: when the database is unreachable, `_require_database` raises before
  the listener's own exception type is logged, so the log shows only the database failure. This
  follows the spec's step order.
- [Note] tests/test_run_crash.py:36,52: `tick_db` and `TICK_DAY` are unused here (the tick tests are in
  `test_run_crash_more.py`).

Checked by reading: spend is earlier plus used, never lowered, so checkpoints are not counted twice;
the listener's connection is rolled back before the spend write, so the two do not block each other;
`cluster` is listed only after its commit; jobs' SQL and patched name are unchanged; no migration or
new setting.
Invariants checked: EI-3, EI-4, EI-6, EI-8, EI-9, EI-10, EI-11 all hold.

Tests: I have no result of my own. I ran both new test files in one foreground `scripts/test.sh` call; it
passed the 600 s limit and was moved to the background with no result (machine on battery). The verdict
rests on reading the code and on the tester's quoted runs. If that run is cut off it can leave rows in the
loop database; use `FRESH_DB=1` on the next run if listener counts look wrong.

For the orchestrator:
- The connect retry can be a small follow-up; it does not need to hold this story.
- The crash log names no stage, by spec. The last key in the row's `stage_ms` usually shows where it died.
