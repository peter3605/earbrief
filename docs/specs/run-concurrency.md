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
   `LISTENER_CONCURRENCY` at once, in `all_listeners` order (by id). Each concurrent run uses **its
   own connection** from the run's engine and commits its own checkpoints. With
   `LISTENER_CONCURRENCY=1` they run one after another (a connection of their own or the shared
   one, either is fine, but the observable behaviour must be today's).
5. The audio cleanup, as today, after every listener's run has ended.

One listener's failure never stops another's (today's rule). Exit status and outcome line are as
today: 1 if any listener has no episode, naming the first failure in `all_listeners` order, not in
finishing order.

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

## Box

`box/docker-compose.box.yml` sets `LISTENER_CONCURRENCY: "2"` on the worker service(s) that run the
morning run (DESIGN §18.8). `GLOBAL_DAILY_SPEND_CENTS` is not set there yet: `after-merge.md`
"Later" asks Peter to set it from EAR-47's cost per listener.
