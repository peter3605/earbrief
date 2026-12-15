# EAR-47: Measure the real cost and run time of one more listener, from the snapshot's pipeline_runs

Story: https://app.notion.com/p/429074d920fe81c49387c9ba9eec6390
Depends on: none

## Goal
The README states the cost and run time production actually recorded, separated into the shared
day (ingest, normalize, cluster) and the per-listener part (script, judge, TTS) as far as the data
allows. It names the gap the story's bar needs (7 days, a second listener on 3 of them) and the
defaults the numbers imply. The orchestrator then blocks the story on that gap; that is expected.

## Context to read
- `work/PLAN.md`, "Ninth run": the snapshot rules and EAR-47's rules. Binding.
- `work/stories.md`, EAR-47 is not there; the board's "Done when" is: "From production
  pipeline_runs over at least 7 days, the README states the shared cost per day (ingest,
  normalize, cluster) and the per-listener cost (script, judge, TTS) and per-listener run time,
  with a second listener included on at least 3 of those days; the numbers set the defaults for
  MAX_ACTIVE_LISTENERS (EAR-55) and the global cap and concurrency (EAR-56)." The estimate in the
  notes is about 10 cents of TTS plus a few cents of script and judge per listener per day.
- `docs/decisions/0008-global-cap-and-concurrency.md` and `src/earbrief/run.py` (~lines 20-180):
  how the cap, concurrency and the per-listener budgets work; `SpendConfig` for pricing.
- The `pipeline_runs` model and where `stage_ms`, `tokens`, `tts_characters`, `cost_cents` are
  written (find them in `src/earbrief/`), so you know what each field means and whether shared
  stages are recorded on the run that built them.
- `eval/cluster_threshold.py`: its snapshot URL guard and read-only connection. Reuse them; do not
  copy them.
- `README.md`: the settings rows for `MAX_ACTIVE_LISTENERS` (~1288), `GLOBAL_DAILY_SPEND_CENTS`
  (~1460), `LISTENER_CONCURRENCY` (~1462); `box/docker-compose.box.yml` ~120-155.

## What to build
1. `eval/run_costs.py`, run as
   `uv run python -m eval.run_costs --snapshot-url postgresql+psycopg://earbrief:earbrief@localhost:5433/earbrief_snapshot`.
   Read-only through the shared guard. It prints a Markdown report of aggregates only: days
   covered, runs per day, distinct listeners per day (a count, never an id), and per stage and in
   total: median, p90 and max of run time; median and max of tokens, TTS characters and cost in
   cents; shared stages separated from per-listener stages where `stage_ms` makes that possible.
   Say in the report what cannot be separated (for example, if cost is recorded only as one total
   per run). The pure aggregation is a function tested on hand-built rows.
2. Run it once on the snapshot. The snapshot has 10 runs, 2026-11-30 to 2026-12-09, all
   `published`, all one listener.
3. README: a "Measured cost and run time (EAR-47)" section with the numbers it supports, the
   command, and the gap stated plainly: no day has a second listener, so the per-listener marginal
   cost and run time with two listeners, and any concurrency effect, are not measured. Then the
   defaults the numbers imply, each with its reasoning, for `MAX_ACTIVE_LISTENERS`,
   `GLOBAL_DAILY_SPEND_CENTS` and `LISTENER_CONCURRENCY`, for example how many listeners fit
   before 06:00 at the measured per-listener time and concurrency 2, and a cap of N listeners'
   median daily cost with headroom. Mark them as implied by one-listener data.
4. Defaults in code: change one only if the implied value is **more conservative** than today's
   (`MAX_ACTIVE_LISTENERS` 10, `LISTENER_CONCURRENCY` 1 in code / 2 on the box, no global cap).
   `GLOBAL_DAILY_SPEND_CENTS` stays unset in code: unset means no cap, as today (EI-11). Put a
   proposed value in the README for the orchestrator to raise with Peter. If you change
   `MAX_ACTIVE_LISTENERS` or `LISTENER_CONCURRENCY`, update its test and README row. Say in the
   report which you changed and why, or that you changed none.
5. `tests/test_run_costs.py`: the aggregation on hand-built rows (median and p90, shared vs
   per-listener split, a day with two listeners counted as such), and the URL guard reused.

## Rules for the snapshot (from the plan; breaking one fails the task)
Read-only, through the module only, URL on the command line; never via `DATABASE_URL`,
`scripts/test.sh` or a test. Commit aggregates only: no listener ids, emails, per-run rows or
dates tied to a person. Your report gives aggregates too.

## Out of scope
Estimating what the data does not show (no "a second listener would cost about X" as a measured
number; an implied default with its reasoning is fine), box settings in
`box/docker-compose.box.yml`, any AWS or SSM change, the admin page.

## Done when
- [ ] `eval/run_costs.py` prints the aggregates on the snapshot; the pure function is tested.
- [ ] README section with every number the snapshot supports, the gap named, implied defaults.
- [ ] Any code default changed is more conservative than today's, with its test and README row;
  `GLOBAL_DAILY_SPEND_CENTS` unset still means no cap (existing test still passes).
- [ ] `scripts/test.sh tests/test_run_costs.py tests/test_cluster_threshold_eval.py` plus the test
  files for any default you changed passes; quote its last line.

## After merge (Peter)
The gap: add a test listener on the box and take a new snapshot after 3 mornings (orchestrator
writes this into after-merge.md and BLOCKED.md).

## Paid calls
none

## Invariants
EI-11: an unset setting behaves as today. EI-4: no listener's data leaves the snapshot.

## Changes
- Fix round 1 (from work/reports/EAR-47-test.md): `render()` prints the "every run built the
  shared stories / no run reused another's" sentence only when no run reused them. Also, from
  "Beyond the brief": a run with an empty `stage_ms` (first-episode jobs, `src/earbrief/jobs.py`
  ~520) is counted apart, not as a run that reused the shared stages; a run with no `finished_at`
  is left out of run-time figures (and counted as such); the README's per-listener row lists only
  stages the snapshot records, or says `rank` was not recorded. Tests for each.
- Fix round 2 (from work/reports/EAR-47-review.md, README only): `MAX_ACTIVE_LISTENERS` leaves out the
  primary (README ~1200), so ten capped listeners mean at least eleven runs. Redo the implied
  defaults: run time about 1,038 + 10 x 117 ≈ 2,210 s; cost 11 x 19.9 ≈ 218 cents median, 11 x 23.0
  ≈ 253 cents on the most expensive measured day. Propose `GLOBAL_DAILY_SPEND_CENTS` 300 (covers 11
  runs at the measured maximum with about 15% headroom), and note that under decision 0008 a day can
  pass the cap by up to `LISTENER_CONCURRENCY` per-listener caps. Say "added at most 117 s on the
  measured days", not "adds at most".
