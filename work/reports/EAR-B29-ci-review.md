# EAR-B29-ci review report

Verdict: PASS
Summary: The table guard in tests/test_listen_events_probes.py now pins the exact four modules
that name `app_listen_events` (account, listen_events, metrics, signals). The old guard said
nothing read the table "yet", so it was always meant to change when a reader arrived. B29 added
those readers by design. The test keeps exact list equality, so a fifth module still fails it.
This updates the guard; it does not weaken it. Only this file is in the task's diff (+9/-3).

Findings:
- [Note] tests/test_listen_events_probes.py:181-194: Checked against decision 0019 and
  docs/specs/app-signals.md. The spec names exactly two readers: `SIGNALS_CTE` in signals.py
  (used by profile and script.py) and the App listening query in metrics.py. Source matches that.
  signals.py:35 and metrics.py:168 only SELECT from the table. The only INSERT is
  listen_events.py:50 and the only DELETE is account.py:288. Callers of the CTE (profile.py,
  script.py) get it by import and never name the table, so allowing exactly these four modules
  is correct.
- [Note] tests/test_listen_events_probes.py:182-183: The docstring says which modules write and
  which read, but the test only checks which modules name the table. A future INSERT, UPDATE or
  DELETE added to signals.py or metrics.py would pass. The B28a guard had the same gap at module
  level, and the brief asked for this exact shape, so no change is needed now. If the guard is
  tightened later: assert that `INSERT INTO app_listen_events`, `UPDATE app_listen_events` and
  `DELETE FROM app_listen_events` appear only in listen_events.py and account.py respectively.
- [Note] The tester reported the substring blind spot: a table name built at runtime, or a reader
  outside src/, gets past the guard. B28a's guard had the same limit, so this is not a regression.

Invariants checked: EI-11 holds. The morning run reads the table only through `SIGNALS_CTE`, the
spec's "Unchanged behaviour" tests cover it, and the guard now pins that path. EI-4 holds:
`SIGNALS_CTE` filters events by `v.listener_id = :listener`, and the metrics query covers every
listener only on the admin page, as the spec says. EI-3, EI-9: no provider calls. No migration,
setting or template change.
For the orchestrator: none. "Narrowing, weakening or deleting a test" is listed under Needs Peter.
This change does none of those: the assertion is still exact equality, and the two new entries
are the readers that spec and decision 0019 name. It is worth one line in STATE.md so Peter sees
that the guard's expected list changed.
