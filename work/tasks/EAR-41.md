# EAR-41: Push an alert when a source is auto-disabled

Story: https://www.notion.so/429074d920fe81cfb548c33f61765463
Depends on: none

## Goal
When ingest disables a source after five consecutive failures, a push notification goes out
naming the source and its last error. Today only a log line records it, so a dead feed silently
thins every episode until someone reads the logs.

## Context to read
- `docs/DESIGN.md` §11: auto-disable is paired with a notification.
- `src/earbrief/ingest.py`: `_record_failure` (around line 438) and its stand-in comment (around
  line 444); `ingest()` (around line 496), which already has an `httpx.AsyncClient`;
  `SourceOutcome.disabled` and `IngestReport`.
- `src/earbrief/guards.py`, "Alerts": `AlertConfig.from_env`, `notify`, `AlertError`,
  `alert_best_effort`. Reuse these; do not write a second ntfy client.
- `tests/test_guards.py`: the `Ntfy` recording sink (around line 233) and the alert tests.
- `tests/test_ingest.py`: `test_five_consecutive_failures_disable_the_source` (around line 433), the
  pattern for the new tests.
- `README.md`: stage 1 ingest (around line 145, "Five consecutive failures disable the source") and
  the alerts section (around line 798).

## What to build
- In `ingest()`, for each source this run disabled, send one notification through the existing
  alert path (`alert_best_effort` or equivalent) with the same client. The message names the source
  (id and name) and its last error; the title says a source was disabled.
- Send it after the run's per-source bookkeeping, not from inside `_record_failure`, so the
  database writes for every source happen first and an alert can never interrupt them.
- An ordinary failure (fail count below the limit), a success and a 304 send nothing. A source
  already disabled is not fetched today, so it sends nothing on later runs either.
- A failed alert (ntfy unreachable, an error status, `AlertError`) is logged and ingest carries on
  and returns its report as usual. `NTFY_TOPIC` unset: no request is made, one log line as
  `alert_best_effort` does today, ingest unchanged (EI-11).
- Remove the stand-in comment in `_record_failure`. Keep the existing warning log line.
- README: stage 1 says a disable also sends a push notification; the alerts section lists it among
  what alerts.
- No new setting.

## Out of scope
- Re-enabling sources, alerting on ordinary failures, batching several disables into one message,
  changing `FAILURES_BEFORE_DISABLE`, any other alert.

## Done when
- [ ] With `NTFY_TOPIC` set and a recording sink (the `Ntfy` pattern): a run that takes a source
      to its fifth consecutive failure sends exactly one notification, whose body contains the
      source's name and its last error; test in `tests/test_ingest.py`.
- [ ] A run where a source fails for the first to fourth time sends nothing; a run of successes
      sends nothing; test.
- [ ] Two sources disabled in the same run give one notification each; a healthy source alongside
      them sends nothing; test.
- [ ] The run after a disable (the source is no longer fetched) sends nothing; test.
- [ ] Sink answering 500, and a sink whose transport raises: ingest returns its normal report, the
      source is still disabled in the database, and the failure is logged; test.
- [ ] `NTFY_TOPIC` unset: no request is made and ingest's report is unchanged; test.
- [ ] The notification contains neither the ntfy topic nor anything from the environment beyond the
      source name and error; asserted in the first test.
- [ ] The stand-in comment in `ingest.py` is gone (`grep -n "Push alerting is its own story"`
      finds nothing).
- [ ] README updated: stage 1 and the alerts section.
- [ ] `scripts/test.sh` passes.

## After merge (Peter)
none (the alert path is the one EAR-18 already uses in production)

## Paid calls
none

## Invariants
- EI-11: `NTFY_TOPIC` unset, or ntfy failing, leaves ingest and the morning run exactly as today;
  an alert never raises out of ingest.
- EI-8: the topic is a secret; it never appears in a log line or message (the existing `notify`
  already guarantees this; do not log the request URL).
