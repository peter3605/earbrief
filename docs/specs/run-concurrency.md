# Spec: the global spend cap and listener concurrency

For EAR-56. Builds DESIGN §18.7 (global cap) and §18.8 (fitting every listener before 06:00) on the
morning run in `src/earbrief/run.py`. Decision `docs/decisions/0008-global-cap-and-concurrency.md`
records the choices. The design wins where this file differs.

## Settings

| Name | Where | Default | Meaning |
|---|---|---|---|
| `GLOBAL_DAILY_SPEND_CENTS` | box compose (left unset there until EAR-47) | unset | The most one episode date may spend across all listeners. Unset, empty, or not a positive integer: no global cap, as today (a bad value logs a warning). |
| `LISTENER_CONCURRENCY` | box compose: `2` | `1` | How many listener episodes (after the primary's) run at once. Unset, or not an integer from 1 to 8: 1 (a bad value logs a warning). 1 is today's behaviour: one after another, on one connection. |

Both are read once per run, in one `from_env` (a small frozen dataclass, `RunLimits`, in `run.py`
or `guards.py`).

## Order of the morning run

1. Sessionize and the profile update, as today.
2. **The primary listener's run, alone**, as today (`shared=True`). It is never stopped by the global
   cap; its own `DAILY_SPEND_CAP_CENTS` still applies.
3. **While the day's stories are not built**, the next listeners run one at a time, each with
   `shared=True`, as today. With `LISTENER_CONCURRENCY=1` a listener's run has built the stories
   only when it ran `cluster` (today's rule, unchanged, EI-11). With `LISTENER_CONCURRENCY > 1` it
   has also built them when it started past `cluster` (resumed past it, or found its episode
   already scripted, rendered or published), so that a rerun can still go concurrent.
4. **Once they are built**, the remaining listeners run with `shared=False`, at most
   `LISTENER_CONCURRENCY` at once, in build order ("Who goes first", below). Each concurrent run uses **its
   own connection** from the run's engine and commits its own checkpoints. With
   `LISTENER_CONCURRENCY=1` they run one after another (a connection of their own or the shared
   one, either is fine, but the observable behaviour must be today's).
5. The audio cleanup, as today, after every listener's run has ended.

One listener's failure never stops another's (today's rule). Exit status and outcome line are as
today: 1 if any listener has no episode, naming the first failure in id order, not in
finishing order.

## Who goes first (EAR-B39, decision 0028)
The global cap can stop a morning before everyone is built, so the order decides who loses.

**Build order** for a run, a pure function of the listeners, their history and the date:
1. The primary, if in the run. Always first and alone, whatever the query below does.
2. Then by **waiting since**, oldest first: the `episode_date` of the listener's latest `published`
   episode **before** the date being built, or, if there is none, the UTC date of `started_at`.
3. Then, for equal dates, by SHA-256 of `"<date being built>:<listener id>"`, then id. This is the
   rotation: it changes each day and never depends on who else is in the run.

The date being built is the run's date; in a tick, each listener's own local date (`Due.day`).
Episodes on or after that date are ignored, so a rerun gives the same order whatever the first run
published. A `skipped`, `failed` or half-built episode is not a published one: the listener goes on
waiting.

- `listeners.build_order(conn, items: Sequence[tuple[Listener, date]]) -> list[Listener]`, one
  query for all of them. `all_listeners` keeps its id order; its other callers do not change.
- Used by the morning run and the tick, for both the one-at-a-time loop and `run_concurrently`,
  whose limiter admits listeners in the order given.
- **Best effort:** if ordering raises anything, a lost connection included, log one line (exception
  type only), make the connection usable again with `_require_database` (roll back, reconnect once),
  and use id order (EI-11). Only if that says the database is unreachable does the run end, as in
  "When a listener's run crashes".
- The final line of the run still names the first failure in **id** order, so it does not change
  from day to day.

**A refused connection is tried once more.** In `run_concurrently`, if `engine.connect()` itself
raises `OperationalError`, connect once more, at once. If that fails too, the database is
unreachable, as in "When a listener's run crashes". Only the connect is retried, never `run_one`.

## The global cap

- **Spent so far** for a date = `SpendConfig.cents(sum(tokens), sum(tts_characters))` over every
  `daily_spend` row for that date, all listeners included (the primary's and the shared stages'
  spend count). A pure-SQL helper in `guards.py`:
  `global_spent_cents(conn, *, episode_date, config: SpendConfig) -> float`.
- `global_cap_reached(conn, *, episode_date, config, cap_cents) -> bool`: `cap_cents` is not None
  and spent so far ≥ `cap_cents`. EAR-59's first-episode jobs call the same function.
- **Checked before each non-primary listener's run starts** (not inside a run). A run already
  started finishes under its own cap. So the day can pass the global cap by at most what the runs
  already in flight spend: `LISTENER_CONCURRENCY` episodes, each under its own cap.
- A listener **skipped** by the cap:
  - gets no episode and no `episodes` row,
  - gets its `pipeline_runs` row, with `failed_stage = 'global_spend_cap'` (`GLOBAL_CAP_STAGE` in
    `guards.py`), no stages run and zero usage, so `pipeline_runs` keeps one row per listener,
  - counts as a failure for the exit status and outcome line (`status=failed
    stage=global_spend_cap listener=<name>`), and appears in the 06:00 missed-publish alert as
    today.
- **One ntfy alert per episode date**, titled `earbrief: global spend cap reached`, naming the date,
  the cap, the amount spent and how many listeners were skipped in this run. "Once per date" holds
  across reruns and (later) jobs: migration `0024_global_cap_alerts.py` adds

  ```sql
  CREATE TABLE global_cap_alerts (
      episode_date date PRIMARY KEY,
      sent_at timestamptz NOT NULL DEFAULT now()
  );
  ```

  The run inserts the date with `ON CONFLICT DO NOTHING RETURNING` in its own short transaction and
  sends the alert only when the insert returned a row. Best effort: a failure to insert or to send
  is logged (no secrets, no topic) and never stops the run. With `NTFY_TOPIC` unset the existing
  `alert_best_effort` warning applies.
- With `GLOBAL_DAILY_SPEND_CENTS` unset nothing is read or written for it, and the run is as today.

## What concurrency must keep

- One `pipeline_runs` row per listener per run (EI-6 unchanged: one episode per listener and date).
- Per-listener budgets: each listener's `TokenBudget`, `CharacterBudget` and `SpendGuard` are its
  own, as today. The LLM, TTS and HTTP clients are shared; nothing a run writes may be kept in
  module or client state shared with another listener's run.
- Every query on per-listener data keeps its `listener_id` condition; a concurrent run never reads
  or writes another listener's rows.
- Output lines are prefixed `[<listener name>]` as today when there is more than one listener.
- Memory: at most `LISTENER_CONCURRENCY` publish stages (ffmpeg) at once, since only that many runs
  exist at once. The worker's `mem_limit` (384m in `box/docker-compose.box.yml`) is not changed.

## When a listener's run crashes (EAR-B38, decision 0027)

A crash is any `Exception` from a listener's run other than `PipelineError`. It is handled the same
way for every listener, the primary included, in the morning run and in the delivery tick, at any
`LISTENER_CONCURRENCY`:

1. Roll that listener's connection back. Its earlier checkpoints stay.
2. Ask the database `SELECT 1` on that connection; if that fails, invalidate the connection and ask
   once more. If it still fails, the database is unreachable: raise `OperationalError`, which ends
   the run as today (`status=failed stage=database`, exit 1; concurrent siblings finish first).
3. Set the listener's `daily_spend` row for the date to what it held before this run plus everything
   this run used (own transaction, `lock_timeout` 5 s), as first-episode jobs do. Never lower.
4. Write the `pipeline_runs` row: `outcome = 'error'`, the real start time, the run's whole token and
   character use and its cost, and the partial result (`started_from`, `stage_ms`).
5. Log the listener id and the exception's type name. Never its message or a traceback: either can
   carry script text or a URL.
6. Return the partial result with stage `error`. The run goes on with the next listener.

Steps 3 to 5 are best effort: a failure in one is logged by type and never stops the others or the
run. In the concurrent phase nothing but cancellation escapes a listener's task.

**Stories.** The partial result lists a stage as run only once its checkpoint has committed, at least
for `cluster`. So a run that crashed after clustering counts as having built the day's stories
(marker included), and one that crashed before has not: the next listener builds them, as after a
`PipelineError`.

**Outcome.** Unchanged: exit 1 and the first failure in id order, here
`status=failed stage=error`, with `listener=<name>` when it is not the primary's.

First-episode jobs keep their own handling (`jobs.py`): they run one listener.

## Box

`box/docker-compose.box.yml` sets `LISTENER_CONCURRENCY: "2"` on the worker service(s) that run the
morning run (DESIGN §18.8). `GLOBAL_DAILY_SPEND_CENTS` is not set there yet: `after-merge.md`
"Later" asks Peter to set it from EAR-47's cost per listener.
