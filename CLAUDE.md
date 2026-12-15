# earbrief

A private daily news podcast: a worker builds one episode each morning, and a
small web app serves the feed, the audio and an admin page. `README.md` is the
reference for the pipeline and its settings.

## Hosting

- earbrief runs on the shared AWS box (`shared-box`, t4g.small arm64, 2 GB RAM
  shared with other apps) defined in `~/Repos/apps-infra`. Read that repo's
  `CLAUDE.md` before changing anything about how earbrief is deployed.
- **web** is the `earbrief-api` container behind the shared Caddy, at
  https://earbrief.peterho.dev. **worker** is not a long-running container:
  systemd timers installed by apps-infra (`earbrief-run` 05:00 ET,
  `earbrief-check` 06:00 ET, `earbrief-audio-sync`) start it with
  `docker compose run`.
- **Database:** the `earbrief` database on RDS Postgres 18 (`shared-postgres`),
  with pgvector. Locally, the docker-compose database on :5433.
- **Secrets:** SSM Parameter Store, `/earbrief/<NAME>`, rendered into
  `/opt/earbrief/.env` on every deploy. Never in this repo. Non-secret settings
  (model ids, rates, `PUBLIC_BASE_URL`) live in `box/docker-compose.box.yml`.
- **Deploys:** merge to `main`; `.github/workflows/image.yml` builds the arm64
  image, pushes it to ECR and runs the `earbrief-deploy` SSM document, which
  runs `box/deploy-box.sh` (pulled out of the image itself) as
  `/opt/earbrief/deploy.sh`.
- **Audio:** episodes are written to `/opt/earbrief/audio` on the box and copied
  to `s3://earbrief-audio-426433020884/` by a host timer. The containers get no
  AWS credentials.
- **AWS access is view-only** (`AWS_PROFILE=apps-view`). Never run
  `terraform apply` or any AWS command that changes something: write the change
  and the exact commands, and Peter runs them as `apps-admin`.

`docs/shared-box.md` is the runbook: the one-time install, checking a morning's
run, and rollback.

## Working rules

- No paid provider calls in CI: live LLM/TTS tests run locally only; CI replays
  recorded replies.

## Agent loop

This repo can also be built by an agent loop. One orchestrator plans and decides; an implementer, a
tester and a reviewer each do one story at a time. Agent definitions are in `.claude/agents/`, their
procedures in `.claude/skills/`, and how to start a run is in `work/README.md`. The loop runs in its
own worktree (`~/Repos/earbrief-loop`, branch `loop/public`).

### Where things are

| Path | What it holds | Who writes it |
|---|---|---|
| `docs/DESIGN.md` | The design everything is built against | Peter (the loop only in EAR-45 and EAR-46) |
| `docs/invariants.md` | Rules that are never traded off (EI-1 ...) | Peter |
| `docs/conventions.md` | Layout, style, test and git rules | Orchestrator |
| `docs/decisions/` | One file per design decision | Orchestrator |
| `docs/specs/` | Contracts a task is built against, where the design leaves detail open | Orchestrator |
| `docs/checklists/` | What only Peter can do or check after merging, and apps-infra changes | Orchestrator |
| `work/PLAN.md`, `STATE.md`, `BLOCKED.md`, `stories.md` | The milestone, the run's log, questions | Orchestrator |
| `work/tasks/EAR-NN.md` | One brief per story | Orchestrator |
| `work/reports/EAR-NN-*.md` | Implementation, test and review reports | The agent that did the work |

### Rules for every agent in the loop

1. Work from the files above. Your conversation can be compacted at any time, so anything that must
   survive goes in a file.
2. Do the one task you were given. If the brief is wrong, unclear or needs a decision, stop and say
   so in your report. Do not guess.
3. The design and specs win over the code, and `docs/invariants.md` wins over everything. Report any
   conflict you find.
4. Write only what your role owns (see the table).
5. Run checks only with `scripts/test.sh`. It runs what CI runs against the loop's own database,
   with no provider keys. The only paid call is `scripts/record-replies.sh`, when a brief says so.
6. Never read `.env`, and never put a secret, token or key anywhere it could be committed or logged.
7. Only the orchestrator commits and pushes, and only to `loop/public`. Nobody merges: merging to
   `main` deploys to production.
8. No AWS, Terraform or SSH, and no changes to `~/Repos/apps-infra`; write the change in
   `docs/checklists/apps-infra/` for Peter.
9. Only the orchestrator touches Launch Control, and only the story it is working on.
10. Keep reports under 40 lines, in the format your role's instructions give.
11. If a permission check or any other guard refuses an action, stop. Do not retry it another way:
    not with a different tool (Edit and Write included), a script or a shell command. Say what was refused in your report, and
    the orchestrator logs it under "Needs Peter". One exception: if Docker or the database is still
    starting, run `scripts/test.sh` once more; if it still cannot reach the database, stop and log it.
    Build governor (2026-12-06): if it refuses an Agent call or a `scripts/test.sh` run because the
    machine is at capacity, do not wait, poll, retry, do the work inline or hand it to another
    role. Finish the current step's bookkeeping, log it under "Needs Peter", update
    `work/STATE.md` with where to resume, and end the run. Peter restarts it.
12. Every implementer and tester report quotes the last line of its final `scripts/test.sh` run
    (`== all checks passed`, or the step that failed). A report that says the suite passed without
    that line is not DONE or PASS. Never report a run you did not make.
13. Never write a wait loop: no `while`/`until` polling, no `pgrep`, no watching an output file, no
    background run you then wait on. Run `scripts/test.sh` in the foreground with a 600000 ms
    timeout and let it return. A stopped run stays stopped; start a new foreground run. There is
    no allowed wait: if something must wait, stop and log it.
14. The full suite (Peter, 2026-12-05 and 2026-12-06). Until EAR-69 lands, agents run a narrowed
    `scripts/test.sh <paths>` covering the task and its neighbours, and a green CI run on the
    pushed commit stands in for the full local run. Once EAR-69 lands, a full local run is
    `scripts/test.sh --shard 1/M` then `2/M` ... `M/M` (M = `DEFAULT_SHARDS` in `scripts/shards.py`,
    now 9), each in its own foreground call under 10 minutes.

### Needs Peter

Agents never decide these. Log them in `work/BLOCKED.md` and carry on with other work.

- Loosening a credibility rule, a threshold or a trust score; anything in `docs/invariants.md`
- Changing `docs/DESIGN.md` beyond EAR-45 and EAR-46
- Adding a dependency
- Anything in AWS, SSM, apps-infra or production data; sending real email
- Legal text being final; App Store, signing and TestFlight
- Pushing anywhere but `loop/public`, merging, releasing
- Narrowing, weakening or deleting a test
