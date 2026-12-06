# EAR-B29-ci: the listen-events table guard test after B29

Story: https://www.notion.so/429074d920fe81198dbdd67323c232b8 (EAR-B29, CI fix)
Depends on: EAR-B29 (eca7283)

## Goal
`tests/test_listen_events_probes.py::test_only_ingestion_and_account_deletion_touch_the_table`
fails on eca7283. B28a wrote it as a guard that nothing reads `app_listen_events` "yet". B29, by
design (decision 0019, spec `docs/specs/app-signals.md`), reads the table in `signals.py`
(`SIGNALS_CTE`) and `metrics.py` (the App listening section).

## What to build
- Update the guard to the readers the B29 spec designed. It must still pin the exact set of modules:
  `account.py`, `listen_events.py`, `metrics.py`, `signals.py`. Any other module that names the table
  must still fail it.
- Rename the test and its docstring to say what it now guards: only ingestion and deletion write the
  table, and only the signals CTE and the metrics page read it. Keep the exact-equality assertion.
- Touch no other file.

## Done when
- [ ] The guard passes with the four modules and would fail for a fifth.
- [ ] `scripts/test.sh tests/test_listen_events_probes.py tests/test_listen_events.py tests/test_signals.py`
      ends `== all checks passed`.

## Paid calls
None.

## Invariants
- EI-11: the morning run reads the table only through `SIGNALS_CTE`, which B29's tests cover.
