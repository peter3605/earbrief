# EAR-41 review report

Verdict: PASS
Summary: `ingest()` now sends one ntfy push per source it disabled, after every source's row is
written, through the existing `alert_best_effort` on the run's client, with a catch-all so an alert
can never raise out of ingest. Small, correct, in scope; the tests (with the tester's additions)
would fail if the ordering, the count, the EI-8 redaction or the failure handling were wrong.

Findings:
- [Should fix] README.md:826: "Tests: `tests/test_ingest.py -k disable`" selects only three of the
  eleven new tests (none of the "fifth failure", "ordinary failures", "failed alert", "without a
  topic", "304" or "unexpected exception" tests contain "disable"). Fix: change it to
  `uv run pytest tests/test_ingest.py`, or rename nothing and use `-k "alert or disable or topic"`
  only if you check it selects all eleven tests and the original
  `test_five_consecutive_failures_disable_the_source`.
- [Note] src/earbrief/ingest.py:588: the message says "after {FAILURES_BEFORE_DISABLE} consecutive
  failures" rather than `outcome.fail_count`. These match today because `sources sync --reenable`
  resets `fail_count` to 0. A source switched back on by hand in SQL without the reset would be
  reported as 5. `outcome.fail_count` would always be accurate, and the warning log line already
  uses the real count.
- [Note] src/earbrief/ingest.py:567: alerts are sent inside the caller's open transaction
  (pipeline.py:283). Each one is bounded by httpx's default 5 s timeout (`new_client` sets none),
  so the worst case is a few seconds more per disabled source. That is acceptable. As the tester
  said, if the commit failed afterwards, the alert would describe a disable that was rolled back.
  The brief's wording allows this.
- [Note] src/earbrief/ingest.py:580: the guards import inside the function is justified, since
  guards imports `new_client` from ingest and a top-level import would make a cycle. The comment
  says why.
- [Note] tests/test_ingest.py:585,750,830: the new tests reach into `RecordedFeeds._handle`. This
  works, but a public `handle` would be cleaner if more tests compose transports like this.
- [Note] When `NTFY_TOPIC` is unset, `alert_best_effort` logs the full message, so the last error
  appears in the logs twice. It contains no secret: it is the source name and an exception
  type/text or an HTTP status.

Invariants checked:
- EI-8 holds: the topic and server never reach the body, title or logs. `notify` does not chain
  httpx errors, and the catch-all logs only the exception type.
- EI-11 holds: no new setting. With the topic unset there is one log line, no request and an
  identical report. A 500, a transport error or any other exception is logged, and ingest returns
  normally.
- EI-1, EI-2 untouched: no threshold changed, and `FAILURES_BEFORE_DISABLE` is still 5.
- EI-3, EI-9 untouched: ntfy is not a paid provider, and the tests use a mock transport.
- EI-4, EI-5 untouched: no per-listener data, no public page.
- EI-10 untouched: no migration.

For the orchestrator: none. Nothing is needed after merge: the topic is already in SSM for EAR-18.
