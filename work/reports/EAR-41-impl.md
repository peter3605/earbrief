# EAR-41 implementation report

Status: DONE
Summary: `ingest()` now sends one ntfy push per source it disabled, after all per-source database
writes, through the existing `alert_best_effort` with the run's client. Title "earbrief: source
disabled"; body has source id, name and last error. Any exception from the alert is caught and logged by type.

Files changed:
- src/earbrief/ingest.py (changed): `_alert_disabled` after the loop; stand-in comment removed (lazy import of guards to avoid a cycle)
- tests/test_ingest.py (changed): seven new tests (one parametrized) with a feeds+ntfy sink
- README.md (changed): stage 1 paragraph and alerts section

Done when:
- One alert on fifth failure, body has name and error, no topic: test_the_fifth_failure_sends_one_alert_naming_source_and_error
- Failures 1-4 and successes send nothing: test_ordinary_failures_and_successes_send_nothing
- Two disabled give two, healthy none: test_each_disabled_source_gets_its_own_alert_and_healthy_ones_none
- Run after disable sends nothing: test_the_run_after_a_disable_sends_nothing
- 500 and raising transport: test_a_failed_alert_is_logged_and_ingest_carries_on (both ids)
- NTFY_TOPIC unset: test_without_a_topic_no_request_is_made
- Stand-in comment gone: grep finds nothing
- README: updated; scripts/test.sh: "all checks passed"

Tests: scripts/test.sh, all checks passed (counts not captured; output was piped through tail), 0 skipped, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none (extra `except Exception` around the alert, to guarantee EI-11)
Questions for the orchestrator: none
