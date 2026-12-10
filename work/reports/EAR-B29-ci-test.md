# EAR-B29-ci test report

Status: PASS
Suite: scripts/test.sh tests/test_listen_events_probes.py tests/test_listen_events.py tests/test_signals.py, 41 passed, 0 skipped, 0 failed
Last line of final run: == all checks passed

Done when:
- The guard passes with the four modules and would fail for a fifth: proven by
  test_only_ingestion_and_deletion_write_and_signals_and_metrics_read_the_table. It still uses
  exact list equality (`assert users == [...]`) on the sorted paths. `grep -rl app_listen_events src`
  finds exactly account.py, listen_events.py, metrics.py and signals.py. Mutation check, run
  against a copy of src/ in the scratchpad (the real src/ was not touched): adding a fifth module
  that names the table raises AssertionError; the four modules pass; removing metrics.py raises
  AssertionError.
- Narrowed run ends `== all checks passed`: confirmed above (ruff, format, alembic, pytest).

Scope checks:
- `git diff HEAD` for this task touches only tests/test_listen_events_probes.py (+9/-3). It
  changes only the guard's name, docstring and expected list. No other assertion in the file
  changed. The rest of the dirty working tree is EAR-B30a's, as the orchestrator said, and none of
  its new files (why.py etc.) name the table.

Tests added: none (the mutation check was a one-off script, not a committed test)
Failures: none

Beyond the brief: the guard matches substrings over src/**/*.py only. A reader that builds the
table name dynamically, or one outside src/, would get past it. Low: this is the same blind spot
the B28a guard had.
Notes: none
