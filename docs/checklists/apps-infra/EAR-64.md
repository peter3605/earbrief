# apps-infra change for EAR-64: staging check before each production deploy

**What it enables:** every deploy first runs one fake-provider morning on the new image against a
separate `earbrief_staging` database, and deploys production only if that run publishes and the
feed serves the episode (decision 0022, `docs/specs/staging.md`). A failure leaves production on
the previous image and sends an ntfy push to production's topic.

**Until it is applied:** nothing changes. With no `/earbrief/staging/DATABASE_URL`, `deploy.sh`
prints `staging: not configured ...` and deploys exactly as before.

**No IAM change is needed:** the box role already reads `parameter/earbrief/*`, which covers
`/earbrief/staging/*`. No change to `box/earbrief-job.sh`, the timers, Caddy or backups either.

Rehearsed on 2026-12-22 with the real image, live feeds, and a Postgres 18 whose staging login may not
create `vector`. The first version of this file would have failed twice: on RDS only an
`rds_superuser` can create `vector`, and staging's run stopped at the ordinary spend cap.

## Order

1. Merge the earbrief EAR-64 PR that raises staging's (fake) spend cap, and let it deploy. **Do this
   before step 3**, or every deploy fails at the staging worker.
2. Merge the apps-infra EAR-64 PR, then as `apps-admin`, from `~/Repos/apps-infra`:
   `git pull && terraform apply`. Expect one in-place change, the `earbrief-deploy` document (its
   timeout goes from 900 to 1800 seconds; the other apps keep 900).
3. Create the staging database and turn the check on. Terminal 1, left open:
   `AWS_PROFILE=apps-admin scripts/db-tunnel.sh`. Terminal 2:
   `AWS_PROFILE=apps-admin scripts/create-earbrief-staging-db.sh`. It should print
   `ok: earbrief_staging@earbrief_staging in extensions` and `DONE`. It is safe to run again.
4. See one failure on purpose (below), then a passing deploy.

## Check

A failure, first:

1. `AWS_PROFILE=apps-admin aws ssm delete-parameter --name /earbrief/staging/FEED_TOKEN`
2. Deploy: `gh workflow run image.yml --ref main` in the earbrief repo. Expect the run to fail with
   `staging check failed at render; production untouched`, and an ntfy push to arrive.
   https://earbrief.peterho.dev/healthz still answers.
3. Run step 3's script again: it writes a new token.

Then a pass: deploy the same way. The log shows reset, migrate, worker (`status=published`), web,
`staging probe: ok <date>`, down, `staging check passed`, then production's steps as before.

## Turning it off, or skipping once

- Off: `AWS_PROFILE=apps-admin aws ssm delete-parameter --name /earbrief/staging/DATABASE_URL`.
  The next deploy behaves as before EAR-64.
- One deploy only (live feeds empty, staging database down, a fix must ship): on the box,
  `sudo -u earbrief touch /opt/earbrief/staging/SKIP_ONCE`. The next deploy prints a banner, skips
  the check and deletes the file. `docs/shared-box.md`, "Staging check", has the rest.
