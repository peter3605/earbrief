# EAR-B32b: Deliver by time zone, part 2: the hourly tick, local episode dates and the per-listener check

Story: https://www.notion.so/429074d920fe8131a051fdf7aa3649c4 (EAR-B32; second of two tasks)
Depends on: EAR-B32a (listeners.time_zone and `listener_time_zone`)

## Goal
With `DELIVERY_BY_TIME_ZONE` on, an hourly tick builds each listener's episode at 05:00 in their own
time zone, dated by their local date, and an hourly check alerts at 06:00 local. With the flag off,
every command behaves exactly as it does today.

## Context to read
- `docs/specs/time-zone-delivery.md`, **Part B**: the contract. Build exactly this, and report
  anything you cannot.
- `docs/decisions/0015-time-zone-delivery.md`: the reasons, and what does not change.
- `docs/checklists/apps-infra/EAR-B32.md`: how the box will call the new commands. The compose
  service names `tick` and `check-tick` come from here.
- `src/earbrief/run.py`:
  - `main` and `_main`: `--date`, `jobs.mark_started` and `mark_finished`
  - `_run_morning`: the lock, primary first, `LISTENER_CONCURRENCY`, the caps, `mark_stories_built`
  - `_run_listener`
- `src/earbrief/worker/__main__.py` and `worker/pipeline.py` (`run_pipeline`, and its `window(...)`
  call).
- `src/earbrief/script.py` `window()`: today's 48-hour window, which ends at midnight UTC after the
  episode date.
- `src/earbrief/guards.py`: `check-published` (`main` about line 387, the check near line 368).
- `src/earbrief/jobs.py`:
  - `in_quiet_window`, `latest_built_date`, and how a job picks `day`
  - `mark_started`, `mark_finished` and `mark_stories_built` on `morning_runs`
- `src/earbrief/listeners.py`: `listener_time_zone`, `TIME_ZONES` (EAR-B32a).
- `box/docker-compose.box.yml`: the `worker`, `check` and `jobs` services, to copy for `tick` and
  `check-tick`.
- `README.md`: the run, the check and settings sections. `docs/shared-box.md`: the timers table.

## What to build
- **Settings.** `DELIVERY_BY_TIME_ZONE` and `SHARED_REFRESH_MINUTES`, as the spec defines them.
  Read both once, where the other run settings are read. Unset means off, and today's behaviour
  (EI-11).
- **Commands.** `worker --tick` and `check-published --tick`, and the flag-on behaviour of the plain
  commands, per the spec's table. `worker --date` still works as today with the flag off. Say in
  your report what it does with the flag on.
- **The tick, with `now` injectable.** It follows spec steps 1–6.
  - Each due listener gets `episode_date` = its own local date. Two listeners due in the same tick
    can have different dates: Pacific/Kiritimati (+14) and Pacific/Honolulu (−10) show the same
    clock time a day apart. Handle that, and test it.
  - The story window ends at `now` and keeps today's length (48 hours).
- **Shared stages and `morning_runs`.** This is the trap in this task.
  - Today `morning_runs` (keyed by `episode_date`) means "the primary's morning run", and
    `jobs.in_quiet_window` reads it for the **ET** date.
  - With local dates, a London tick at 05:00 UTC already carries the ET date. If it writes that
    date's `finished_at`, first-episode jobs would run during the primary's 05:00 ET tick.
  - The quiet window must still protect the primary's tick. Prove it with a test.
  - Record shared-stage freshness so that `SHARED_REFRESH_MINUTES` works, and
    `latest_built_date` (jobs) keeps returning a date whose stories exist.
  - Choose how to do both (columns on `morning_runs`, or a small additive table). Say in the report
    what you chose and why.
- **The tick check**, per the spec: one ntfy push per check run that names the missed listeners, in
  today's format. When the database is unreachable, alert as today.
- **First-episode jobs**, flag on: the date rule in the spec.
- **From EAR-B32a's review (should-fix).** `POST /account/time-zone` with no `time_zone` field
  resets the zone to ET with a 303. Once the tick ships, that would silently move a listener's
  delivery time. Make it a 400 with the zone unchanged: give `posted_zone` (`app.py`) a `missing`
  argument, onboarding keeps ET, the account route treats missing as invalid. Update the missing-field
  case of `test_account_empty_zone_is_400_and_missing_saves_et` in `tests/test_time_zones_probes.py`
  to expect 400 and an unchanged zone, rename it, and list it under "Tests whose expected result
  changed" (stricter, not weaker).
- **Compose.** Add two services in `box/docker-compose.box.yml`, copied from `worker` and `check`
  (same memory limits, `profiles: ["jobs"]`):
  - `tick`: command `["worker", "--tick"]`
  - `check-tick`: command `["python", "-m", "earbrief.guards", "check-published", "--tick"]`

  Do not set `DELIVERY_BY_TIME_ZONE` anywhere; Peter sets it after merge.
- **Docs.**
  - README: the flag, what each command does with it on and off, the :30/:45 zone note, the skipped
    hour (no catch-up), and that EAR-B32a's "nothing schedules by it yet" is no longer true.
  - `docs/shared-box.md`: the timers table gets the two hourly timers, marked "after EAR-B32's
    apps-infra change".

**What happens to the primary if the new code fails.**
- Flag off: no new code path runs; this is the default, and it has a test.
- Flag on: the primary is chosen and built first in the 05:00 ET tick. An exception while choosing
  or building any other listener (for example a bad `time_zone` value in a row) is logged, that
  listener is skipped, and the primary's episode still publishes. Prove it with a test.
- A row whose `time_zone` is not in `TIME_ZONES` is treated as ET. Log it once per tick.

## Out of scope
- Changing the global cap, `/admin/metrics` on-time (it stays ET), or the 04:45 ET quiet window's
  start.
- Any apps-infra file (Peter's checklist is written), and `DESIGN.md`.
- Catching up missed ticks automatically.
- Showing the zone anywhere new, and any web change.

## Done when
- [ ] Flag off: `worker` dates by UTC and builds every started listener, as today; `worker --tick`
  logs "delivery by time zone is off", exits 0 and builds nothing; `check-published` behaves as
  today; `check-published --tick` sends nothing. Checked by tests.
- [ ] Flag on, with injected `now`: an LA listener is due at 13:00 UTC in December and not at 05:00
  UTC; a London listener is due at 05:00 UTC in December and at 04:00 UTC in July; an Auckland
  listener's episode_date is a day ahead of the UTC date; and Kiritimati and Honolulu, due in the
  same tick, each get their own date. Checked by tests.
- [ ] A rerun of the same tick changes nothing for a published `(listener, D)` and resumes a failed
  one (EI-6). Checked by a test.
- [ ] Shared stages run when the primary is due, are reused within `SHARED_REFRESH_MINUTES`, and
  run again after it. The value is clamped to 30–1440. Checked by tests.
- [ ] The story window ends at the tick's `now`: a story published after `now` is never used.
  Checked by a test.
- [ ] A tick that does not include the primary never ends the quiet window for the primary's ET
  date, and `latest_built_date` still returns a built date. Checked by tests.
- [ ] Tick check: an LA listener with nothing published is named at 14:30 UTC in December and not
  at 13:30 UTC; a listener who started after 05:00 local today is not named; one push per check
  run. Checked by tests.
- [ ] Jobs, flag on: before 05:00 local the job gets yesterday's local date; from 05:00 local it
  gets today's. Checked by tests.
- [ ] The primary still publishes when another listener's build fails, or when another listener's
  `time_zone` is invalid. Checked by a test.
- [ ] `POST /account/time-zone` without the field is a 400 and changes nothing. Checked by a test.
- [ ] `tick` and `check-tick` services in the box compose, and no flag set there.
- [ ] README and `docs/shared-box.md` updated.
- [ ] `scripts/test.sh` passes, and the report quotes its last line.

## After merge (Peter)
`docs/checklists/apps-infra/EAR-B32.md` (timers, flag, removing the ET timers), linked from
`docs/checklists/after-merge.md` by the orchestrator. The real check is the first morning with the
flag on: the primary is on time on `/admin/metrics`, and no alert arrives.

## Paid calls
none. The prompts do not change.

## Invariants
- **EI-4:** each listener's date, zone and episode are its own. Choosing one listener never reads
  or writes another's rows beyond what today's run does.
- **EI-6:** ticks are idempotent per `(listener, episode_date)`.
- **EI-10:** any schema change only adds columns or tables.
- **EI-11:** the flag unset means today's behaviour, and the new timers do nothing until it is set.
- **EI-8:** tick and check logs and the ntfy push name listeners by id, as today, and carry no
  token, secret or email address.

## Running the suite
- Run `scripts/test.sh` in the foreground with a 600000 ms timeout, or with `run_in_background` on
  the Bash call, and wait for its notification.
- No `pgrep`/`ps` wait loops; they match their own command line and never end.
- Never more than one suite at a time.
