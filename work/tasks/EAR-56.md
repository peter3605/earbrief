# EAR-56: Add a global daily spend cap and fit every listener's episode before 06:00

Story: https://www.notion.so/429074d920fe8161b6b6e5a42c33ec12
Depends on: EAR-46 (done)

## Goal
The morning run gets two things it does not have yet:
- a spend cap across all listeners, which stops new listener episodes once it is reached, with
  one alert;
- bounded concurrency for listener episodes once the day's stories are built.

With both, every listener's episode can fit before 06:00 without the primary listener's episode
ever being at risk.

## Context to read
- `docs/specs/run-concurrency.md`: **the contract**. Build exactly this, and report any part you
  cannot.
- `docs/decisions/0008-global-cap-and-concurrency.md`: why the cap is checked before a run starts,
  why the parallel part waits for the stories, why each run gets its own connection, and why the
  alert is kept in a table.
- `docs/DESIGN.md` §18.7 and §18.8.
- `src/earbrief/run.py`: `_main` and `_run_listener` (today's sequential loop, `shared_done`,
  run rows, alerts, the outcome line).
- `src/earbrief/guards.py`: `SpendConfig`, `SpendGuard`, `daily_spend`, `alert_best_effort`,
  `SPEND_CAP_STAGE`.
- `src/earbrief/worker/pipeline.py`: `run_pipeline`, `SHARED_STAGES`, and `PipelineResult`. You
  need these to tell whether a run built the stories or started past them.
- `src/earbrief/runs.py`: what a `pipeline_runs` row records.
- `tests/test_run.py` and `tests/test_guards.py`: the end-to-end run fixtures to reuse (mocked
  feeds, the offline LLM, the fake TTS, real ffmpeg).
- `tests/test_accounts_probes.py`: how a test uses real committed rows on separate connections and
  cleans up after itself.
- `box/docker-compose.box.yml`: the worker service and its `mem_limit`.
- `README.md`: the morning run section ("Every listener ..." and the spend cap) and the settings
  table.

## What to build
Everything in `docs/specs/run-concurrency.md`:
- the settings `LISTENER_CONCURRENCY` (default 1) and `GLOBAL_DAILY_SPEND_CENTS` (default unset,
  meaning no global cap), with their warnings on bad values;
- the new run order: the primary alone, then one at a time until the stories are built, then
  bounded concurrency, each concurrent run on its own connection;
- `global_spent_cents`, `global_cap_reached` and `GLOBAL_CAP_STAGE` in `guards.py`;
- the skip, its `pipeline_runs` row, its outcome, and the once-per-date alert;
- migration `0024_global_cap_alerts.py`;
- `LISTENER_CONCURRENCY: "2"` on the morning-run worker service in `box/docker-compose.box.yml`;
- the README: the morning run section and the settings table.

**If the new code fails:** the primary's episode runs first and on its own, as today. Neither the
global cap nor concurrency applies to it. If the cap check or the alert insert raises, log it and
carry on as if there were no cap, so a broken cap never costs an episode.

## Out of scope
- First-episode jobs, the jobs table and the advisory lock that jobs share with the morning run
  (EAR-59). Only `global_cap_reached` is made ready for EAR-59 to call.
- Per-time-zone delivery (EAR-B32).
- Setting `GLOBAL_DAILY_SPEND_CENTS` on the box. Changing any `mem_limit`. Any apps-infra change.
- Changing the per-listener cap, its default, or how `SpendGuard` prices usage.
- Measuring real provider rate limits. That needs paid calls and production, so it is listed in
  `after-merge.md`.

## Done when
- [ ] **Unset settings mean today (EI-11):**
  - With both settings unset, the existing `tests/test_run.py` and `tests/test_guards.py` pass
    unchanged.
  - With several listeners, the runs happen one after another in id order. A test records the
    order in which runs start and end.
- [ ] **Bad values:** `LISTENER_CONCURRENCY` of `0`, `9`, `x` or empty means 1, and
  `GLOBAL_DAILY_SPEND_CENTS` of `0`, `-5`, `x` or empty means no cap. Each bad (non-empty) value
  logs a warning. Checked by unit tests.
- [ ] **Bounded concurrency:** with `LISTENER_CONCURRENCY=2` and four listeners besides the
  primary, a fake-provider run checks all of the following:
  - the primary's run ends before any other listener's starts;
  - never more than 2 listener runs are in flight at once, and at some point exactly 2 are;
  - every listener's episode is published;
  - there is exactly one `pipeline_runs` row per listener.
  The in-flight count is measured by the test, for example by wrapping `run_pipeline` or the TTS
  client. Checked by a test.
- [ ] **Stories first:** the primary's run fails before `cluster` (for example a feed error that
  stops ingest, or a failing normalize). The next listener then builds the stories alone, with
  `shared=True`, and only after it the rest run concurrently. No two runs ever run a shared stage
  at once. Checked by a test.
- [ ] **Rerun:** running the same date twice with `LISTENER_CONCURRENCY=2` leaves one episode per
  listener and the same audio bytes (EI-6), and the second run publishes nothing new. Checked by a
  test.
- [ ] **Global cap:**
  - Set a cap that the primary's episode alone reaches. The primary still publishes. Every other
    listener is skipped with no episode row and a `pipeline_runs` row with
    `failed_stage='global_spend_cap'`.
  - The exit status is 1, and the outcome line is `status=failed stage=global_spend_cap
    listener=<first skipped>`.
  - Exactly one ntfy request is sent, through a mocked transport.
  Checked by a test.
- [ ] **One alert per date:**
  - A second run of the same date sends no second alert, because `global_cap_alerts` already holds
    that date.
  - A different date alerts again.
  - With the cap unset, `global_cap_alerts` is never written.
  Checked by tests.
- [ ] **Spend counted across listeners:** `global_spent_cents` sums every listener's `daily_spend`
  for the date, priced by `SpendConfig.cents`, and ignores other dates. `global_cap_reached` is
  False with the cap at None, True at exactly the cap. Checked by unit tests.
- [ ] **A broken cap costs no episode:** if `global_cap_reached` raises (monkeypatched), the run
  logs it and every listener still publishes. Checked by a test.
- [ ] **Isolation (EI-4):** under concurrency, each listener's episode holds only segments picked
  for that listener, and each listener's `daily_spend` row holds only its own usage. Checked by a
  test that compares against a sequential run, or that checks per-listener rows.
- [ ] Migration 0024 upgrades and downgrades on a database that already has rows. Checked by the
  existing migration tests or a new one.
- [ ] **Timing (information only, not a pass/fail gate):** the implementer's report gives the
  wall time of a fake-provider run with 10 listeners at `LISTENER_CONCURRENCY` 1 and at 2. Use the
  concurrency test's setup or a one-off local script, and do not commit a script.
- [ ] `box/docker-compose.box.yml` sets `LISTENER_CONCURRENCY: "2"` for the morning run only, with
  a comment citing §18.8 and EAR-47.
- [ ] README updated:
  - the morning run section: the run order, concurrency, the global cap and its alert;
  - the settings table: `LISTENER_CONCURRENCY`, `GLOBAL_DAILY_SPEND_CENTS`.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`:
- The first morning with two or more listeners: the journal order, every listener published,
  memory under 384m with two encodes at once, and one run row per listener.
- Later: set `GLOBAL_DAILY_SPEND_CENTS` from EAR-47, and raise `LISTENER_CONCURRENCY` only if the
  numbers say so.

## Paid calls
none

## Invariants
- **EI-4:** concurrent runs never read or write another listener's rows. Every per-listener query
  keeps its `listener_id` condition.
- **EI-6:** one episode per listener and date, never replaced, also under concurrency and on a
  rerun.
- **EI-8:** the alert and the logs carry no ntfy topic, secret or email.
- **EI-10:** migration 0024 only adds a table.
- **EI-11:** both settings unset means today's behaviour. On the box, only `LISTENER_CONCURRENCY`
  changes.

## Changes

- After implementation (2026-12-02), two deviations the orchestrator accepts:
  - A listener whose episode is already published is never skipped by the global cap. It spends
    nothing, and skipping it would report a published episode as failed on a rerun.
  - With `LISTENER_CONCURRENCY=1`, the runs keep today's shared connection, as the spec allows.
- After review round 1 (2026-12-02): spec step 3 is corrected. With `LISTENER_CONCURRENCY=1` the
  stories count as built only when a run ran `cluster` (today's rule). The started-past-`cluster`
  rule applies only when concurrency is above 1. Two rerun tests cover this. With the primary
  already published: concurrency unset means the next listener starts with `shared=True`; at
  concurrency 2 it starts with `shared=False`. Also: README line 66's bare test-command line must
  end in "covers it.", as the other sections do.
