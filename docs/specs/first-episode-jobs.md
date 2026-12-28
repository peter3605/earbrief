# Spec: first-episode jobs

For EAR-59. Builds DESIGN §18.6 on the onboarding (`docs/specs/onboarding.md`), the morning run
(`src/earbrief/run.py`) and the global cap (`docs/specs/run-concurrency.md`). Decision
`docs/decisions/0011-first-episode-jobs.md` records the choices. The design wins where this file
differs.

## Settings

| Name | Where | Default | Meaning |
|---|---|---|---|
| `FIRST_EPISODE_JOBS` | web (box compose, set to `1` since EAR-67) | unset | `1`: finishing onboarding queues a first-episode job. Anything else: no job is queued, and the subscribe page says the first episode is made in the next daily run (`delivery_words.first_episode`, EI-11). |

The job runner itself needs no setting: with no queued jobs it does nothing.

## Storage

Migration `0026_jobs.py` (additive, EI-10):

```sql
CREATE TABLE jobs (
    id           bigserial PRIMARY KEY,
    listener_id  bigint NOT NULL REFERENCES listeners(id),
    kind         text NOT NULL CHECK (kind IN ('first_episode')),
    status       text NOT NULL DEFAULT 'queued'
                 CHECK (status IN ('queued', 'running', 'published', 'failed', 'skipped')),
    episode_date date,                -- set when the job starts
    outcome      text,                -- a stage name or reason, never a message or a secret
    created_at   timestamptz NOT NULL DEFAULT now(),
    started_at   timestamptz,
    finished_at  timestamptz,
    UNIQUE (listener_id, kind)        -- one first episode per account
);

CREATE TABLE morning_runs (
    episode_date      date PRIMARY KEY,
    started_at        timestamptz NOT NULL,
    stories_built_at  timestamptz,
    finished_at       timestamptz
);
```

EAR-60's account deletion deletes the listener's `jobs` rows (DESIGN §18.9 lists jobs).

## The episode-build lock

One Postgres session-level advisory lock, `EPISODE_BUILD_LOCK` (a fixed bigint constant in a new
module `src/earbrief/jobs.py`, distinct from accounts' `_INVITE_LOCK`), held on a dedicated
connection that does nothing else:

- **The morning run** takes it with `pg_advisory_lock` at the start of `_main`, before sessionize,
  and holds it until the run ends (released in `finally`, and by the connection closing).
  - It waits for it with `lock_timeout` of 20 minutes. A job holds it for at most 15 minutes, and no
    job starts from 04:45 ET, so the wait is normally zero.
  - If the wait times out, the run logs a warning, sends one ntfy alert
    (`earbrief: morning run did not get the build lock`), and **runs anyway**: the primary's episode
    matters more than the overlap, and the episodes table's `(listener_id, episode_date)` key still
    prevents two episodes (EI-6).
  - `--dry-run` takes no lock.
- **A job** takes it with `pg_try_advisory_lock` and never waits. Not acquired: the job stays queued
  and the runner exits 0.

## The morning-run marker

The morning run (not a dry run) records its own progress in `morning_runs`, each write in its own
short transaction:
- **At start:** inserts `(episode_date, started_at=now)` `ON CONFLICT (episode_date) DO UPDATE` set
  `started_at = now`, `finished_at = NULL`. `stories_built_at` is kept, so a rerun keeps it.
- **When the day's stories are built** (the existing `_built_stories` / `cluster` detection): sets
  `stories_built_at = now` if NULL.
- **At the end, always** (in `finally`, also when the run fails or raises): sets `finished_at = now`.

A failure to write the marker is logged and never stops the run (the same best-effort rule as the
global-cap alert).

## Queueing

- `jobs.enqueue_first_episode(conn, listener_id, *, now) -> None`: `INSERT ... ON CONFLICT
  (listener_id, kind) DO NOTHING`. A second call, or a second account flow, never adds a row.
- `POST /onboarding/topics` (since EAR-B44) calls it inside the same transaction as `onboarding.complete`, when
  `FIRST_EPISODE_JOBS=1`. `POST /onboarding/feed-link` never queues.

## The runner

A new worker entry: `python -m earbrief.jobs run-next` (argparse, like `earbrief.guards`), the box
compose service `jobs` (profile `jobs`, the `x-app` anchor, `./audio:/data/audio`, `mem_limit:
384m`, `restart: "no"`). A once-a-minute systemd timer runs it (apps-infra, Peter). Each run
handles **at most one job** and exits:

1. **Stale jobs:** any `running` job whose `started_at` is over 20 minutes ago is set `failed`,
   `outcome = 'stale'` (its process was killed, and its lock went with its connection).
2. **The quiet window:** if the time in America/New_York (`local.TIMEZONE`) is at or after 04:45,
   and today's (ET date) `morning_runs` row has no `finished_at`, and it is before 08:00 ET: exit 0,
   nothing done. From 08:00 the window ends even when the morning run never started or never
   finished, so jobs never stay queued all day; the lock still keeps a running morning run and a job
   apart.
3. **Pick** the oldest `queued` job (`FOR UPDATE SKIP LOCKED`). None: exit 0.
4. **Lock:** `pg_try_advisory_lock(EPISODE_BUILD_LOCK)` on the runner's lock connection. Not
   acquired: exit 0, the job stays queued.
5. **Date:** the job's `episode_date` is the latest `morning_runs.episode_date` with
   `stories_built_at` set. With no such row (the first days after deploy), the latest
   `pipeline_runs.episode_date` whose `stage_ms` has a `cluster` key. With neither: the job stays
   queued, exit 0.
6. **Already has one:** if the listener has a `published` episode for that date, the job is set
   `published` with no run (EI-6).
7. **Global cap:** `guards.global_cap_reached(conn, episode_date=..., config=..., cap_cents=
   RunLimits.from_env().global_cap_cents)`. Reached: the job is set `skipped`, `outcome =
   'global_spend_cap'`, and `alert_global_cap` (once per date) is called. No `pipeline_runs` row is
   written for a skipped job.
8. **Run:** set the job `running` (`started_at`, `episode_date`) and commit, then run that listener
   through the morning run's own per-listener path (`_run_listener` or a function factored out of
   it, with `shared=False`, the same `preflight` clients, a fresh `TokenBudget` and
   `CharacterBudget`, and the per-listener `SpendGuard` inside `run_pipeline`). It writes one
   `pipeline_runs` row as a morning run does.
9. **The 15-minute stop:** the run gets a deadline of 15 minutes from step 8.
   - The `checkpoint` callable passed to `run_pipeline` checks the deadline **before** it commits;
     past it, it raises `JobTimeout`, so the stage in flight is rolled back and nothing past the
     last commit is published.
   - The whole run is also wrapped in `anyio.fail_after` with the same deadline, for a call that
     hangs.
   - On a timeout the job is set `failed`, `outcome = 'timeout'`.
   - The apps-infra unit has `TimeoutStartSec=17min` as the last backstop (step 1 cleans up after
     it). See `docs/checklists/apps-infra/EAR-59.md`.
10. **End:** `published` when the episode is published; otherwise `failed` with `outcome` = the
    failed stage (`spend_cap`, `script`, ...). Release the lock. Exit 0 for any job outcome (a
    failed job is not a failed timer run), 1 only for an error in the runner itself.
11. **An unexpected error (EAR-59b):** an exception from the run that is neither a timeout nor a
    stage failure is rolled back and accounted for exactly as a timeout is (step 9): `daily_spend`
    is set to its value before the job plus the run's whole `tokens.used` and `chars.used`, and one
    `pipeline_runs` row is written with `outcome = 'error'` and that usage. The job is set `failed`,
    `outcome = 'error'`, and the runner still exits 1. Accounting is best effort: if it fails it is
    logged and the job is still settled and the exit status is unchanged.

**A failed, skipped or stale job is never retried.** The listener gets their episode from the next
morning run as usual. A failure alert follows `_run_listener`'s existing rules.

## The 06:00 check

`check_published` leaves out a listener whose `started_at` is later than that date's
`morning_runs.started_at`: they were not in that morning's run, and their first episode is the
job's. With no `morning_runs` row for the date, the check is as today.

## Onboarding and the subscribe page

- **Double submit:** `onboarding.complete` locks the listener row (`SELECT ... FOR NO KEY UPDATE`) first.
  If the listener is already started, it stores no second setup row and does not seed again. It
  still calls `finish`, so it returns a working token and the browser's last response shows a
  valid link. The "Make my episode" button is disabled on submit by a few lines of script in the page.
- **Progress:** the subscribe page's notice (`role="status"`, `aria-live="polite"`) shows the job's
  state. A small script polls `GET /onboarding/first-episode` every 10 seconds while the state is
  `queued` or `running`, and stops on any other state or after 15 minutes. Without JavaScript the
  notice shows the state at render time and a "Check again" link to `/onboarding/subscribe`.
- `GET /onboarding/first-episode` (session, the user's own listener, 404 rules as onboarding)
  returns JSON `{"state": ..., "message": ...}`, `Cache-Control: no-store`. It holds no token,
  URL or email. The states and their messages:

  | State | When | Message |
  |---|---|---|
  | `none` | no job (the setting off) | `delivery_words.first_episode` (`docs/specs/delivery-words.md`) |
  | `queued` | job queued | "Your first episode is queued. It’s usually in your podcast app within five minutes." |
  | `running` | job running | "Your first episode is being made now." |
  | `published` | job published | "Your first episode is in your podcast app." |
  | `later` | failed, skipped or stale | the same words as `none` |

- `GET /onboarding/subscribe` for a started user shows the same notice (no URL, as today).

## What stays as it is

- The primary listener's morning episode runs first and is never touched by a job. The lock and
  marker writes are additions around `_main`; with no jobs queued the morning run behaves as today,
  except that it holds one more connection.
- A job never runs ingest, normalize or cluster.
- No job is queued for the primary or any listener created by `admin add-listener`.

## Tests

Use `OfflineLLMClient(RESPONDERS)`, `FakeTTSClient()` and the `tests/test_run.py` and
`tests/test_multi_listener.py` fixtures. Fix the clock by passing `now` into the runner's
functions. Each of these gets a test:
- Onboarding with the setting on queues exactly one job. A second finish (double submit), or
  `feed-link`, adds none, and the double submit stores one setup row. With the setting off, no job.
- After a morning run has built the stories, `run-next` publishes the new listener's episode for
  that date. `/feed.xml` with their token lists it, and the job is `published`. The primary's
  episode and rows are unchanged.
- Before that morning's stories exist (before 04:45 ET), the job uses the latest built date.
- The quiet window: 04:50 ET with no finished marker does nothing. After `finished_at`, the job
  runs. At 08:05 ET with no marker at all, the job runs.
- The lock is held (another connection holds `EPISODE_BUILD_LOCK`): the job stays queued.
- The listener already has a published episode for the date: `published`, with no pipeline run.
- The global cap is reached: `skipped`, with one `global_cap_alerts` row.
- A failed job (the script stage fails): `failed` with the stage, no episode published, and no
  retry on the next `run-next`.
- A timeout (a checkpoint past the deadline): `failed`, `timeout`, nothing published.
- A stale `running` job older than 20 minutes becomes `failed`, `stale`.
- Morning run: the marker's three timestamps are written, `finished_at` even when the run raises;
  it waits for the lock held by a job connection and proceeds after a short test `lock_timeout`
  with the alert.
- `check_published` leaves out a listener started after the morning run's `started_at`.
- `GET /onboarding/first-episode`: each state, 404 without a session, user B never sees user A's
  job (EI-4), no-store.
- Migration 0026 upgrades and downgrades with rows.
