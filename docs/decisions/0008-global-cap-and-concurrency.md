# 0008: The global spend cap and listener concurrency

Date: 2026-12-02. Story: EAR-56. Spec: `docs/specs/run-concurrency.md`.

## Decision

- **The cap is checked before a listener starts, not inside a run.** DESIGN §18.7 says no *new*
  episode starts once the cap is reached. Stopping a run halfway would waste what it already spent
  and leave a half-voiced episode. Each run in flight is still bounded by its own cap, so the most
  a day can pass the global cap by is `LISTENER_CONCURRENCY` per-listener caps. We chose this over
  reserving each run's cap ahead of time, which would stop listeners while there was still room.
- **Spend is summed from `daily_spend`** and priced with the same `SpendConfig` as the per-listener
  cap, so the two caps can never disagree about what a token or a character costs. Failed runs'
  spend counts too.
- **The concurrent part starts once the day's stories exist.** Ingest, normalize and cluster write
  shared tables. Two runs building them at once would race. So listeners run one at a time until
  one run has built them (the primary's, nearly always), as today, and only then in parallel.
- **Each concurrent run has its own connection.** A SQLAlchemy connection is not safe to share
  between tasks, and each run commits its own checkpoints. The run's engine uses `NullPool`, so the
  morning run holds at most `LISTENER_CONCURRENCY + 1` connections, well inside RDS's limit.
- **One alert per date, kept in a table.** A rerun of the same date, or an EAR-59 job, must not
  send the alert again, and nothing in memory survives a rerun. `global_cap_alerts` is one
  additive table with the date as its key (EI-10).
- **A skipped listener is a failure in the outcome and gets a `pipeline_runs` row.** Peter sees it
  in `/admin/metrics` and in the 06:00 check, and the run row count stays one per listener.
- **Defaults until EAR-47 measures:** `LISTENER_CONCURRENCY` defaults to 1 in code (EI-11) and is 2
  on the box (§18.8). `GLOBAL_DAILY_SPEND_CENTS` is unset everywhere. Both go in `after-merge.md`
  under "Later".
