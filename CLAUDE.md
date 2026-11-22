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
