# EAR-B29-ci implementation report

Status: DONE
Summary: Updated the app_listen_events guard test to pin the four modules B29 designed
(account, listen_events, metrics, signals). Exact-equality assertion kept; renamed with a docstring
saying only ingestion/deletion write and only signals CTE and metrics read.

Files changed:
- tests/test_listen_events_probes.py (changed): renamed guard to
  test_only_ingestion_and_deletion_write_and_signals_and_metrics_read_the_table, expects four modules

Done when:
- Guard passes with four modules, fails for a fifth: exact list equality on sorted module paths
- Narrowed run ends all checks passed: scripts/test.sh tests/test_listen_events_probes.py tests/test_listen_events.py tests/test_signals.py

Tests: narrowed scripts/test.sh, 41 passed, 0 skipped, 0 failed
Last line of final run: == all checks passed
Migrations: none
Paid calls: none
Tests whose expected result changed: test_only_ingestion_and_account_deletion_touch_the_table (renamed): B29 reads the table by design
Deviations from the brief: none
Questions for the orchestrator: none
