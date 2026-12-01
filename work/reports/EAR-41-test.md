# EAR-41 test report

Status: PASS
Suite: scripts/test.sh, 1157 passed, 0 skipped, 0 failed (18 deselected live tests; ruff, format, migrations, Worker tests all passed)

Done when:
- Fifth failure sends exactly one alert naming source and last error: proven by test_the_fifth_failure_sends_one_alert_naming_source_and_error
- Failures 1-4 and successes send nothing: proven by test_ordinary_failures_and_successes_send_nothing; 304 by test_a_304_sends_no_alert (added)
- Two disabled give one each, healthy none: proven by test_each_disabled_source_gets_its_own_alert_and_healthy_ones_none
- Run after a disable sends nothing: proven by test_the_run_after_a_disable_sends_nothing
- Sink 500 and raising transport, ingest returns, source disabled, failure logged: proven by test_a_failed_alert_is_logged_and_ingest_carries_on[status-500|transport-raises]; non-httpx exception by test_an_unexpected_alert_exception_never_leaves_ingest (added)
- NTFY_TOPIC unset, no request, report unchanged: test_without_a_topic_no_request_is_made checked only the disabled list; now proven in full by test_without_a_topic_the_report_matches_a_run_that_alerted (added; whole IngestReport equal, one "NTFY_TOPIC is not set" line)
- Notification has no topic or other environment values: proven by the first test (topic) and test_the_alert_carries_no_server_or_topic_and_the_disable_warning_stays (added; custom NTFY_SERVER absent from body, title and logs)
- Stand-in comment gone: `grep -n "Push alerting is its own story" -r src` finds nothing
- README stage 1 and alerts section: read in the diff, both updated
- scripts/test.sh passes: yes, run 3 (see Notes)

Tests added:
- tests/test_ingest.py: 304 sends nothing; alerts are sent only after every source row is written (inspects the DB from inside the ntfy handler: both dead sources already disabled, the healthy source's items already stored); with no topic the report equals the report of an identical run that alerted; a RuntimeError from the transport is logged by type and does not leave ingest, and the topic is not logged; custom NTFY_SERVER and topic never appear in the body, title or logs, and the existing disable warning line is kept

Failures: none

Beyond the brief:
- Low: the "no topic" log line from alert_best_effort includes the full message, so the source's last error is logged twice (once by _record_failure). Harmless; no secret involved.
- Low: alerts run after the DB writes but before the caller commits (ingest's caller owns the transaction). If the commit later failed, an alert would describe a disable that was rolled back. Matches the brief's wording ("database writes happen first").

Notes: the first run after adding tests failed only on ruff format of my new test; fixed with `ruff format tests/test_ingest.py`. I also ran the new tests once with `uv run pytest` directly before the full script. Suite takes about 4m40s.
