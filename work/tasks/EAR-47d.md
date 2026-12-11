# EAR-47d: Give the jobs service the global spend cap (part of EAR-47; the story stays blocked)

Story: https://app.notion.com/p/429074d920fe81c49387c9ba9eec6390
Depends on: none (EAR-47c, fb52518, set the cap on `worker` and `tick`)

## Goal
Every service that builds an episode gets `GLOBAL_DAILY_SPEND_CENTS=300` from one place. Today
only `worker` and `tick` set it, but the `jobs` service (first episodes, EAR-59) also checks it
(`src/earbrief/jobs.py` ~350-370 via `morning.RunLimits.from_env()`), so once `FIRST_EPISODE_JOBS`
is on, first episodes would skip the cap. Peter's plan: `work/PLAN.md`, "Eleventh run".

## Context to read
- `work/PLAN.md`, "Eleventh run": the decision for this task.
- `box/docker-compose.box.yml`: the `x-app` anchor's `environment: &settings` block, and the
  `worker`, `tick` and `jobs` services. Note which services merge `*settings`: `web`, `worker`,
  `tick` and `jobs` say `<<: *settings`; `check`, `check-tick` and `oneshot` inherit `environment`
  from `<<: *app`, which is the same `*settings` mapping.
- `src/earbrief/run.py` ~140-180: `RunLimits.from_env()` (the only reader of the variable).
- `tests/test_public_site_claims.py` ~80-95 and ~355-370: the EAR-47c tests that require `worker`
  and `tick` to set the cap and read it through `RunLimits` as 300.
- `tests/test_delivery_tick.py::test_the_box_compose_has_the_two_hourly_services_and_sets_no_flag`:
  `tick`'s environment must equal `worker`'s.
- `README.md` line ~1463 (settings table row) and ~1530 (EAR-47 section), and
  `docs/shared-box.md` if it names the services that set the cap.

## What to build
1. `box/docker-compose.box.yml`: move `GLOBAL_DAILY_SPEND_CENTS: "300"` with its comment (300 cents
   a date across all listeners, Peter 2026-12-10, a launch guard re-measured after launch) into the
   shared `&settings` block, and remove it from `worker` and `tick` (and the "Same cap as worker"
   comment). The comment should say it is shared so every service that builds an episode
   (`worker`, `tick`, `jobs`) has the same cap. Value stays `"300"`. Do not touch
   `LISTENER_CONCURRENCY` or `AUDIO_CLEANUP`: the orchestrator checked that `jobs.py` never uses
   `limits.concurrency` and does not read `AUDIO_CLEANUP`, so they stay on `worker` and `tick` only.
   If you find otherwise, stop and report it; do not change those values.
2. Tests: widen the EAR-47c test so that, after YAML parsing with merge keys resolved (PyYAML's
   `safe_load` resolves `<<`), each of `worker`, `tick` and `jobs` resolves
   `GLOBAL_DAILY_SPEND_CENTS` to a positive integer, and the `RunLimits` check reads 300 for each
   of the three. Removing the cap from any one of them (for example a service-level override to
   `""`) must fail a test. Keep the existing assertions' strength; do not weaken or delete any
   test. The tick/worker equality test must still pass unchanged.
3. Confirm, and say in your report, what the other services that now receive the variable do with
   it: `web`, `check`, `check-tick` and `oneshot` (which runs `worker --dry-run` at deploy). The
   expected answer is that none of them reads it, or `--dry-run` reads it without spending or
   refusing anything. If `--dry-run` or `web` would behave differently with it set, stop and report.
4. `README.md` (and `docs/shared-box.md` if relevant): where it says the box sets 300, say it is
   set once for every service that builds an episode. The code default stays "none: no global cap".
5. Run `scripts/test.sh tests/test_public_site_claims.py tests/test_delivery_tick.py tests/test_deploy_box.py tests/test_legal_pages.py tests/test_run_concurrency.py tests/test_run_concurrency_more.py`
   plus any other test that reads the compose file (`grep -rln docker-compose.box tests`) or
   `jobs.py` (`tests/test_jobs*.py` if present). Quote the last line.

## Out of scope
`src/` (no code change), any value change, `LISTENER_CONCURRENCY`, `AUDIO_CLEANUP`,
`FIRST_EPISODE_JOBS`, public pages, other services' settings, and the orchestrator's files
(`docs/checklists/`, `work/` except your report).

## Done when
- [ ] `GLOBAL_DAILY_SPEND_CENTS: "300"` appears once in `box/docker-compose.box.yml`, in the
  `&settings` block, and nowhere in `worker` or `tick`.
- [ ] A test proves `worker`, `tick` and `jobs` each resolve it to 300 through `RunLimits`, and fails
  if any one of them loses it: `tests/test_public_site_claims.py` (or wherever the EAR-47c test is).
- [ ] The tick/worker environment-equality test passes unchanged: `tests/test_delivery_tick.py`.
- [ ] The report states what `web`, `check`, `check-tick` and `oneshot` (`worker --dry-run`) do
  with the variable.
- [ ] README says the box sets 300 for every service that builds an episode.
- [ ] Narrowed `scripts/test.sh` run passes; quote its last line.

## After merge (Peter)
None new. The orchestrator removes the "Before you do (EAR-47c review)" warning from the EAR-59
item in `docs/checklists/after-merge.md`.

## Paid calls
none

## Invariants
EI-11: unset in code still means no cap; the box sets a valid value. The cap stops only listener
episodes after the primary's (decision 0008) and first-episode jobs, never the primary's own run or
the feed. Services that do not build episodes must behave exactly as today.

## Changes

- 2026-12-10 (answer to the implementer's BLOCKED): step 5's file list was too wide for one 600 s
  call. No `src/` file changes in this task, so `tests/test_run_concurrency*.py` and
  `tests/test_legal_pages.py` are dropped. The narrowed run is
  `scripts/test.sh tests/test_public_site_claims.py tests/test_delivery_tick.py tests/test_deploy_box.py`,
  one foreground call; CI on the pushed commit stands in for the rest (CLAUDE.md rule 14).
