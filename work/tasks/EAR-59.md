# EAR-59: Make a new listener's first episode right after onboarding

Story: https://www.notion.so/429074d920fe81329ed6c28329f4f399
Depends on: EAR-56, EAR-58 (both done)

## Goal
Finishing onboarding queues a one-off episode for that listener, built from the latest shared
stories with no new ingest. A once-a-minute runner builds it, so it is in their feed within about
five minutes, and the subscribe page shows its progress. The morning run and jobs never build
episodes at the same time.

## Context to read
- `docs/specs/first-episode-jobs.md`: **the contract**. Build exactly this, and report any part you
  cannot.
- `docs/decisions/0011-first-episode-jobs.md`: why there is a marker table, why the lock is
  session-level, why the morning run proceeds after 20 minutes, and why failed jobs are not retried.
- `docs/DESIGN.md` §18.6, §18.7 and §18.8.
- `docs/specs/run-concurrency.md` and `docs/specs/onboarding.md`.
- `docs/checklists/apps-infra/EAR-59.md`: the timer Peter installs. It calls the `jobs` compose
  service with no arguments, so that service's command is the runner.
- `src/earbrief/run.py`:
  - `_main`, `_Morning` (`run_one`, `_capped`, `_skip`, `_built_stories`);
  - `_run_listener`, `preflight`, `alert_global_cap`, `RunLimits` and `main`.
- `src/earbrief/worker/pipeline.py` `run_pipeline` (`checkpoint`, `RESUME_AT`, `SHARED_STAGES`),
  and how the script stage picks stories for an episode date (`window`). Confirm a job dated
  yesterday finds yesterday's stories, and say so in the report.
- `src/earbrief/guards.py`: `global_cap_reached`, `check_published` and its argparse `main` (the
  pattern for `python -m earbrief.jobs run-next`).
- `src/earbrief/local.py` `TIMEZONE`.
- `src/earbrief/accounts.py`: the `_INVITE_LOCK` advisory-lock precedent.
- `src/earbrief/onboarding.py` (`complete`, `finish`) and `src/earbrief/web/app.py`
  (`onboarding_about_save`, the subscribe routes).
- The template `onboarding_subscribe.html`.
- `box/docker-compose.box.yml` (the `worker` and `check` services).
- Tests:
  - `tests/test_run.py` fixtures, and `tests/test_multi_listener.py` (the `shared=False` run,
    `add_listener`);
  - `tests/test_run_concurrency.py` (the global cap, and the migration test pattern);
  - `tests/test_onboarding.py`.
- `README.md`: the morning run, the guards and the onboarding sections, and `docs/shared-box.md`.

## What to build
Everything in `docs/specs/first-episode-jobs.md`:
- **Migration** `0026_jobs.py` (`jobs` and `morning_runs`).
- **`src/earbrief/jobs.py`:** `EPISODE_BUILD_LOCK`, `enqueue_first_episode`, the runner and its
  `run-next` command.
- **Morning run:** the lock and the marker in `run.py`.
- **`check_published`:** the change for late joiners.
- **Onboarding:**
  - the double-submit guard in `onboarding.complete`, and the disabled "Continue" button;
  - queueing behind `FIRST_EPISODE_JOBS`;
  - `GET /onboarding/first-episode`, and the progress notice and polling script on the subscribe
    page.
- **The `jobs` compose service** in `box/docker-compose.box.yml`: profile `jobs`, the app anchor,
  the audio volume, `mem_limit: 384m`, `restart: "no"`, and command `python -m earbrief.jobs
  run-next`. Do **not** set `FIRST_EPISODE_JOBS` there.
- **The tests**, and the README and `docs/shared-box.md` notes: what the jobs timer does, how to
  read a job's state, and how to run one by hand.

**Who may see what:** `GET /onboarding/first-episode` needs a session and returns only the session
user's own job state. No session, or no listener, gets 404 (the onboarding rules). The response
holds no token, URL or email.

**If the new code fails in the morning run:**
- A failure to take the lock: proceed with an alert.
- A failure to write the marker: logged and ignored.
- Neither may stop or delay the primary listener's episode beyond the 20-minute lock wait. A test
  checks the marker failure.

## Out of scope
- Retrying failed jobs, other job kinds, and an admin view of jobs.
- The account page (EAR-60). Deleting `jobs` rows on account deletion is EAR-60's, and the spec
  notes it.
- Counting onboarding's own model calls in `daily_spend` (decision 0011).
- Changing `run_pipeline`, the stages, the prompts, or which listeners the morning run builds.
- Any change in `~/Repos/apps-infra`, which is Peter's (the checklist exists). No new dependency.

## Done when
- [ ] **Queueing:**
  - with `FIRST_EPISODE_JOBS=1`, finishing onboarding queues exactly one job;
  - a double submit stores one setup row and one job, and returns a working token;
  - `POST /onboarding/feed-link` queues nothing;
  - with the setting unset, there is no job and the page keeps the "tomorrow" line.
  Checked by tests.
- [ ] **A job builds the episode:** after a morning run has built the stories, `run-next`
  publishes the new listener's episode for that date. `/feed.xml?t=` lists it, and the job is
  `published` with one `pipeline_runs` row. The primary listener's episode and rows are unchanged,
  and no shared stage ran. Checked by a test.
- [ ] **The date:** before the day's stories exist, a job uses the latest built date, and the
  fallback works with no `morning_runs` rows. With no built date at all, the job stays queued.
  Checked by tests.
- [ ] **The quiet window and the lock:**
  - 04:50 ET with no finished marker does nothing;
  - a finished marker lets the job run;
  - at 08:05 ET with no marker, the job runs;
  - with the lock held elsewhere, the job stays queued.
  Checked by tests with a fixed clock.
- [ ] **Outcomes:**
  - an already-published episode → `published`, with no run;
  - global cap reached → `skipped`, with one alert row;
  - the script stage fails → `failed` with the stage, and the job is never retried;
  - a checkpoint past the deadline → `failed`, `timeout`, nothing published;
  - a stale `running` job → `failed`, `stale`.
  Checked by tests.
- [ ] **Morning run:**
  - the marker's timestamps are written, and `finished_at` even when the run raises;
  - a marker write failure does not stop the run;
  - with the lock held by another connection, the run waits, then proceeds with an alert after a
    short test `lock_timeout`;
  - with no jobs, the existing run tests pass unchanged.
  Checked by tests.
- [ ] **The 06:00 check:** it leaves out a listener started after that date's morning run started,
  and is unchanged with no marker. Checked by tests.
- [ ] **Progress:** `GET /onboarding/first-episode`:
  - returns each state's message from the spec's table, with `no-store`;
  - gives 404 without a session;
  - shows user B nothing of user A's job (EI-4).
  The subscribe page shows the notice and the polling script, and passes the EAR-57 structure test.
  Checked by tests.
- [ ] **Migration 0026** upgrades and downgrades on a database with rows. Checked by a test.
- [ ] README and `docs/shared-box.md` updated (the jobs timer, job states, running one by hand),
  with the test command that covers it.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
Added to `docs/checklists/after-merge.md`:
- Apply `docs/checklists/apps-infra/EAR-59.md`, then set `FIRST_EPISODE_JOBS: "1"` on `web`.
- Onboard a test invite and see the first episode in a real podcast app within about five minutes.
- The next morning, check that the run's journal shows no lock wait, and that `morning_runs` has
  `finished_at`.

## Paid calls
none. Jobs reuse the morning run's per-listener path and prompts unchanged. Tests use
`OfflineLLMClient` and `FakeTTSClient`.

## Invariants
- **EI-4:** a job builds only its own listener. The progress route reads only the session user's
  job.
- **EI-6:** one episode per listener and date. A job never replaces a published episode, and the
  lock keeps a job and the morning run off the same listener and date.
- **EI-8:** job `outcome` holds a stage name only. Nothing logs a token, email or feed URL.
- **EI-10:** migration 0026 only adds tables.
- **EI-11:** with `FIRST_EPISODE_JOBS` unset nothing is queued, and the morning run behaves as today
  except for the lock and the marker. The primary's episode always runs first.

## Changes

- After review round 1 (2026-12-03, PASS with two should-fix items), fix round 1 does exactly these
  (see `work/reports/EAR-59-review.md` and `work/reports/EAR-59-test.md`):
  1. `src/earbrief/jobs.py`: run the listener with `labelled=True`, so a job's failure alert names
     the listener. The failed-stage test checks the alert names it.
  2. `box/docker-compose.box.yml`: the comment names `earbrief-first-episodes.timer`, and the
     header comment lists the new timer and the `jobs` service.
  3. **A timeout must not lose spend.** When a job hits its deadline, the stage in flight is rolled
     back, and so are its `daily_spend` records, so real spend escapes the per-listener and global
     caps. After the rollback, the runner makes that listener's and date's `daily_spend` include the
     run's whole usage (from the job's `TokenBudget` and `CharacterBudget`), with nothing counted
     twice. It also writes the run's `pipeline_runs` row with `outcome = 'timeout'` and that usage,
     as spec step 8 says every run does. The timeout test checks both. Do this in `jobs.py` (or a
     small helper beside the existing spend writes) without changing `run_pipeline`. If that cannot
     be done, stop and report BLOCKED with the reason.
- Noted, not changed: a timed-out job can leave the listener's episode part-built for its date
  (the tester's second finding). Nothing retries it, and that listener's next episode comes from the
  morning run as usual.
