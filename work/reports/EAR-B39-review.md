# EAR-B39 review report

Verdict: PASS
Summary: `build_order` matches the spec: one query, a pure sort, own date per listener. Ordering
runs only after the primary's episode, and its fallback, timeouts and rollback are right. The connect
retry covers the connect only. Two should-fixes, neither in behaviour. Review by reading; I ran no tests.

Findings:
- [Should fix] src/earbrief/run.py:22-28 and tests/test_run_concurrency.py:7: docstrings describe the
  old order. "Both settings unset is the sequential run of before" and "unset means one run after
  another in id order" are no longer true: the order after the primary changes with both unset.
  Fix: in run.py say that after the primary, listeners go longest wait first
  (`listeners.build_order`, EAR-B39, decision 0028), and that both settings unset means one at a time
  with no global cap. In the test docstring replace "in id order" with "in build order (id order here:
  `add_listeners` starts guests a day apart)".
- [Should fix] tests/durations.json: no entry for the three `test_build_order*` files or the two
  `test_run_crash*` files, so `shards.py` guesses 2 to 4 s each. Using the tester's times (splits
  within each pair assumed), I estimate shard 3/9 at about 500 s and shard 1/9 at about 400 s,
  against a 240 s target and a 600 s cap. Fix: record the five files' seconds, then raise
  `DEFAULT_SHARDS` to the smallest M that keeps every shard at 240 s or less (probably about 12),
  with decision 0021 and CLAUDE.md rule 14 to match. Partly left by EAR-B38; fine as a follow-up.
- [Note] src/earbrief/run.py:718: the re-raise accepts any `DBAPIError` with a lost connection, but
  `_run_morning` catches only `OperationalError`. Another type would escape without the
  `status=failed stage=database` line. psycopg normally raises `OperationalError` here, so unlikely.
- [Note] src/earbrief/listeners.py:89: the per-listener `max(episode_date)` is served by the
  `UNIQUE (listener_id, episode_date)` constraint; the cost on the box is negligible.
- [Note] tests: the edits to existing tests set start dates only; no assertion was weakened.
- [Note] README: the misplaced sentence is with the orchestrator, so not raised here.

Invariants checked: EI-3, EI-4 (only ids and dates are read, joined on `listener_id`; none are shown),
EI-6, EI-8 (the new log lines carry the exception type only), EI-9 (cap checks unchanged), EI-10 (no
migration), EI-11 (primary first and alone, before the query) all hold
For the orchestrator:
- The spec lets a connection lost while ordering end the run, and the code follows it. Before this
  story, a connection found dead at that point cost at most one guest: `run_one` reconnects once
  (decision 0027). Now it costs every remaining guest, for a query the spec calls best effort.
  Consider a follow-up: on a lost connection, call `_require_database(conn)` and use id order, so only
  an unreachable database ends the run. It needs a spec change, and
  `test_a_lost_connection_while_ordering_ends_the_run_after_the_primary` would change with it.
- The new order applies even with no global cap set. The brief and spec ask for this and no new setting
  is involved, so I do not read it as breaking EI-11.

## Re-review (fix round 1)

Verdict: PASS
Summary: all four changes are made as asked. By reading only; I ran no tests and take the
implementer's results as reported.

Earlier findings:
- Lost connection while ordering: fixed. `in_build_order` (run.py:706-721) sends every failure through
  `_require_database`, then uses id order. Only an unreachable database ends the run, always as
  `OperationalError`, so the `DBAPIError` note is closed too. The two new tests cover both cases.
- Stale docstrings: fixed in run.py and tests/test_run_concurrency.py.
- Durations and shards: fixed. Five entries added, no other changed. `DEFAULT_SHARDS = 12`;
  `tests/test_shards.py` checks that it is the smallest M within 240 s.
- README and spec agree with the code, and the misplaced README sentence is back in its place.

New findings:
- [Note] tests/durations.json: `test_build_order_run.py` is recorded at 234.5 s, against the 240 s
  per-file limit in `tests/test_shards.py`. A slightly slower re-recording would fail that test;
  the next tests for this area belong in `test_build_order_more.py`.

Invariants checked again: EI-8 (type only in the log line), EI-11 (primary built before ordering;
an ordering failure costs no episode while the database answers) hold
For the orchestrator: CLAUDE.md rule 14 still says "now 9"; already set aside for Peter in the brief.
