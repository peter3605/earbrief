# EAR-64: Add a staging environment and run a fake-provider morning before each production deploy

Story: https://www.notion.so/429074d920fe819f92f4d32e1968868a
Depends on: none

## Goal
Today a merge to `main` deploys straight to production. After this task, when staging is configured,
`deploy.sh` first runs one fake-provider morning on the same image against a separate
`earbrief_staging` database, checks that it published and that the feed serves the episode, and
deploys to production only if it did. A failure leaves production untouched and sends an ntfy push.
With staging unconfigured, the deploy is exactly as today. The AWS and apps-infra part (database,
SSM parameters, document timeout) is Peter's and is not in this task.

## Context to read
- `work/stories.md`, "EAR-64".
- `docs/decisions/0022-staging-check-in-deploy.md`: why the check sits inside `deploy.sh`, and the gate.
- `docs/specs/staging.md`: the contract for everything below. Build to it.
- `box/deploy-box.sh`: the steps, `fail`, `render_env` (reuse it with a per-call required list).
- `box/docker-compose.box.yml`: the pattern for the new staging compose file.
- `.github/workflows/image.yml`: the PR `build` job's compose validation and the `push` job's wait.
- `src/earbrief/guards.py` (`notify`, `alert_best_effort`, the `check-published` CLI): the pattern
  for a small `python -m` CLI and for sending ntfy.
- `src/earbrief/run.py` (`main`, `outcome`): the worker's flags and last line.
- `docs/shared-box.md`: the runbook to extend.
- `README.md`: the settings table and the deploy section.

## What to build
1. `src/earbrief/staging.py` with `reset`, `probe` and `alert`, as the spec says, plus
   `tests/test_staging.py`. Pure functions where possible (the name guard, the feed check), with
   httpx through an injectable client and the database through the `conn`-style fixtures.
2. `box/docker-compose.staging.yml`, as the spec says.
3. `box/deploy-box.sh`: step 0b, as the spec says. Update the header comment's step list. Keep it
   shellcheck-clean.
4. `.github/workflows/image.yml`: validate the staging compose file in the PR job; raise the wait
   deadline to 1860 s, with a comment pointing at the apps-infra document timeout.
5. A test of `deploy-box.sh` itself, `tests/test_deploy_box.py`: run the script with bash, with
   stub `docker`, `aws`, `flock`, `stat`, `timeout` and `runuser`-free stubs on `PATH` in a temp
   `APP_DIR`, each stub appending its argv to a log, so the tests can assert the order of what ran.
   Set `EB_DEPLOY_EXTRACTED` to the SHA and `EB_DEPLOY_LOCKED=1` so it skips step 0. Must run on
   macOS (BSD userland) and Linux CI: stub anything GNU-only.
6. `docs/shared-box.md`: a "Staging check" section: what it does, how to read a failure, the
   `SKIP_ONCE` escape hatch, how to turn it off (delete the parameter), and that the one-time setup
   is in `docs/checklists/apps-infra/EAR-64.md` (the orchestrator writes that file; just link it).
7. `README.md`: the `python -m earbrief.staging` command and the two SSM parameters in the settings
   table.

## Out of scope
- Anything in `~/Repos/apps-infra`, AWS, or SSM. Do not run AWS commands.
- Changing production's deploy steps 1-6 beyond renumbering comments.
- A recorded-feed (offline ingest) mode. Live feeds are the decision.
- Changing `docker-compose.box.yml`.

## Done when
- [ ] `staging reset` refuses (exit 2, no SQL run) without `EARBRIEF_STAGING=1`, and refuses for a
      database name not ending `_staging` (e.g. `earbrief`, `earbrief_staging_old`... decide and test
      the exact rule: name ends with `_staging`); with both, it empties the schema and `AUDIO_DIR`.
      Tested against the loop database using a throwaway `*_staging` database or schema the test
      creates and drops, never the test database's own `public` schema.
- [ ] `staging probe` passes on a feed with an item for the date whose enclosure answers 200 audio;
      fails with a one-line reason for: no `/healthz`, feed 404, no item for the date, enclosure 404
      or empty. The token never appears in its output (test asserts it). Mocked HTTP.
- [ ] `staging alert` sends one push with the SHA and step; exit 2 without `NTFY_TOPIC`. Mocked HTTP.
- [ ] `deploy-box.sh` with no `/earbrief/staging/DATABASE_URL` runs no staging command, prints the
      "not configured" line, and goes on to step 1 as before (stub log).
- [ ] With staging configured and the stub worker printing `status=published`: reset, migrate,
      worker, web up, probe, down -v run in that order, all before the first production compose
      command or the write of `/opt/earbrief/.env`.
- [ ] With the stub worker failing (or the probe failing): no production compose command runs,
      `/opt/earbrief/.env` is not rewritten, `down -v` still runs, the alert runs with
      `-e NTFY_TOPIC` and no topic value in any argv, and the script exits non-zero naming the step.
- [ ] An SSM read error for `/earbrief/staging` fails the deploy (not treated as unconfigured).
- [ ] `SKIP_ONCE` skips the check, is deleted, and prints the banner.
- [ ] The staging compose file forces `LLM_PROVIDER=fake`, `TTS_PROVIDER=fake`, blank `NTFY_TOPIC`
      for every service but `alert`, has no `container_name`, and is not on `edge` (a pytest that
      parses it with PyYAML if already a dependency, else reads it as text; no new dependency).
- [ ] `shellcheck box/deploy-box.sh` is clean if shellcheck is installed locally (say in the report
      if it is not; CI runs it).
- [ ] README and `docs/shared-box.md` updated.
- [ ] `scripts/test.sh tests/test_staging.py tests/test_deploy_box.py tests/test_guards.py` passes
      (narrowed run, CLAUDE.md rule 14; add any test file whose subject you touched).

## After merge (Peter)
Added by the orchestrator to `docs/checklists/after-merge.md`: apply
`docs/checklists/apps-infra/EAR-64.md`, then watch the next deploy's staging step in the workflow
log, and once deliberately break staging (e.g. `SKIP_ONCE` absent and a bad `FEED_TOKEN`) to see the
ntfy push and production untouched.

## Paid calls
none. Staging forces fake providers; tests use mocked HTTP.

## Invariants
- EI-3 / EI-9: staging can never call a paid provider: fake providers forced in `environment`.
- EI-8: no token, topic or database URL in argv, output, or logs; `.env` files mode 600.
- EI-10: nothing here runs AWS; the stubs stand in for `aws` in tests.
- EI-11: with the parameter unset, `deploy.sh` does exactly what it does today. A staging failure
  never touches production, so the next morning runs on the previous image.
- EI-4 does not arise: staging has only its seeded primary listener.

## Changes
- Fix round 1 (review CHANGES, work/reports/EAR-64-review.md): spec amended. `AWS_REGION` is
  exported in `main` before step 0b (test: the aws stub logs the region and it is never unset).
  The alert runs as `docker run --rm -e NTFY_TOPIC "$IMAGE" ...`, not a compose `alert` service,
  so it is sent even when the first staging `.env` render fails (test). On a `web` or `probe`
  failure, `logs --tail=80 web` is printed before `down -v` (test), and docs/shared-box.md says so.
