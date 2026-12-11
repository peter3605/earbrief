# earbrief on the shared box

earbrief runs on `shared-box`, the t4g.small (arm64, 2 GB) in the apps AWS
account that `~/Repos/apps-infra` defines. This is the app-side runbook; the
infrastructure side is apps-infra's README, "earbrief".

## How it fits together

| Piece | Where | What |
|---|---|---|
| web | container `earbrief-api` (compose project `earbrief-box`, service `web`) | the feed, the audio, admin and feedback pages. Behind the shared Caddy at https://earbrief.peterho.dev, reached over the `edge` network. 160m memory cap. |
| worker | `docker compose run` of service `worker`, from `earbrief-run.timer` at 05:00 America/New_York | the daily run. Its last line is `status=published` or `status=failed stage=<stage>`. 384m cap. |
| check | service `check`, from `earbrief-check.timer` at 06:00 America/New_York | one ntfy push unless today's episode is published |
| tick | service `tick`, from an hourly timer, after EAR-B32's apps-infra change (`docs/checklists/apps-infra/EAR-B32.md`) | `worker --tick`: builds each listener whose local time is 05:00-06:00. Does nothing until `DELIVERY_BY_TIME_ZONE` is set. 384m cap. |
| check-tick | service `check-tick`, from an hourly timer, after EAR-B32's apps-infra change | `check-published --tick`: one ntfy push naming listeners still without an episode at 06:00 local. Does nothing until the flag is set. |
| jobs | service `jobs`, from `earbrief-first-episodes.timer` every minute (apps-infra, `docs/checklists/apps-infra/EAR-59.md`) | `python -m earbrief.jobs run-next`: builds at most one queued first-episode job and exits, doing nothing with none queued. 384m cap. |
| audio | `/opt/earbrief/audio` on the host, owned by uid 10001 | mounted read-write into the worker and read-only into web at `/data/audio`. `earbrief-audio-sync.timer` copies `episodes/*.mp3` to `s3://earbrief-audio-426433020884/episodes/` hourly. |
| database | RDS `shared-postgres`, database and login `earbrief` | pgvector, created once by the master user |
| secrets | SSM `/earbrief/<NAME>` | rendered into `/opt/earbrief/.env` (mode 600) on every deploy |
| settings | `box/docker-compose.box.yml` | model ids, rates, `PUBLIC_BASE_URL`: not secret, so versioned |

A deploy is a merge to `main`: `.github/workflows/image.yml` builds the arm64
image, pushes it to ECR and runs the `earbrief-deploy` SSM document, which runs
`box/deploy-box.sh` (taken out of the image itself) as `/opt/earbrief/deploy.sh`.
It renders `.env`, migrates, runs `worker --dry-run`, then replaces web and
checks Caddy can reach it. Any failure before the last two steps leaves the old
web serving. The timers always run the image `.env` names, so the next morning
uses the new code.

## Settings in SSM

| Name | What | Made by |
|---|---|---|
| `DATABASE_URL` | the RDS login | `scripts/create-app-db.sh earbrief` (apps-infra) |
| `LLM_API_KEY`, `TTS_API_KEY` | the `earbrief-box` OpenAI key | already there (EAR-01) |
| `FEED_TOKEN` | the secret in the feed URL. Changing it breaks every subscription. | you, below |
| `ADMIN_TOKEN` | opens `/admin` and `/setup` | you, below |
| `LISTEN_SALT` | hashes listener addresses. **Never change it**, or every listener's history splits in two. | you, below |
| `NTFY_TOPIC` | the ntfy topic alerts go to; the name is the secret | you, below |
| `EMAIL_IN_SECRET` | the email Worker's bearer token, once EAR-B8 ships | EAR-B8 |
| `DAILY_SPEND_CAP_CENTS` | optional; overrides the default 33 | you, if you decide to |
| `staging/DATABASE_URL` | the `earbrief_staging` login. Its presence turns the staging check on; unset, deploys are as before. | apps-infra, `docs/checklists/apps-infra/EAR-64.md` |
| `staging/FEED_TOKEN` | the token the staging probe fetches the feed with. Required when the check is on. | you, same checklist |
| `MEDIA_SIGNING_KEY` | optional; signs audio and chapters URLs so an episode cannot be fetched by guessing its id. Changing it changes every URL. Not in `deploy-box.sh`'s required list. | you; see `docs/checklists/apps-infra/EAR-40.md` |

`deploy-box.sh` refuses to deploy without the first seven. Anything else under
`/earbrief/` is passed through as an environment variable, but a name that
`box/docker-compose.box.yml` sets explicitly always wins over SSM.

## Staging check

When SSM has `/earbrief/staging/DATABASE_URL`, `deploy.sh` runs one fake-provider morning on the
image being deployed before it touches production (`docs/specs/staging.md`, decision 0022). It
resets the `earbrief_staging` database and audio volume, migrates from zero, runs the worker for
today's UTC date, starts a staging web and probes its feed for that date's audio, then always
removes the staging containers and volume. Providers are forced to `fake` and the worker has no
ntfy topic, so it cannot spend or push. Production's `.env`, containers and database are not
touched until it passes. Feeds are fetched live.

On a failure the deploy stops, production keeps serving the previous image, and one ntfy push says
which step failed for which SHA. To read it, open the workflow's "Print deploy output" step: it
names the step (`render`, `reset`, `migrate`, `worker`, `web` or `probe`) and prints that step's
last 40 lines; for `web` and `probe` it also prints the staging web's last 80 log lines, since
the container is removed afterwards. A run where every feed is empty fails at `worker` (`stage=script`).

- **Skip it once** (empty live feeds, staging database down, a fix must ship): on the box,
  `sudo -u earbrief touch /opt/earbrief/staging/SKIP_ONCE`, then deploy. The next deploy prints a
  `STAGING CHECK SKIPPED` banner and deletes the file.
- **Turn it off:** delete the `/earbrief/staging/DATABASE_URL` parameter. The next deploy prints
  `staging: not configured` and goes on as before.
- An SSM read error for `/earbrief/staging` fails the deploy; it is never read as "off".

The one-time setup (database, parameters, the document's 1800 s timeout) is in
`docs/checklists/apps-infra/EAR-64.md`.

## One-time install

Run from `~/Repos/apps-infra` as `AWS_PROFILE=apps-admin`, after both EAR-16
PRs are merged. `BOX` below is `$(terraform output -raw box_instance_id)`.

1. **Apply apps-infra.** `terraform plan` should add only earbrief's resources
   (ECR repo, deploy role and document, audio bucket and policy, the sync
   document, two alarms, a watchdog alarm) and update the box role's policy and
   `shared-caddy-sync`/`shared-monitoring-sync`. Then `terraform apply`.

2. **Create the user and directories:**
   `aws ssm send-command --document-name earbrief-sync --instance-ids "$BOX"`.
   Nothing is deployed yet, so it installs the timers disabled and says so.

3. **Database.** Terminal 1, left open: `scripts/db-tunnel.sh`. Terminal 2:

   ```sh
   scripts/create-app-db.sh earbrief
   PGPASSWORD=$(aws ssm get-parameter --name /shared/RDS_MASTER_PASSWORD \
       --with-decryption --query Parameter.Value --output text) \
     docker run --rm -e PGPASSWORD postgres:18-alpine psql \
       "host=host.docker.internal port=15432 user=postgres_admin dbname=earbrief sslmode=require" \
       -c 'CREATE EXTENSION IF NOT EXISTS vector;'
   ```

   Close the tunnel afterwards.

4. **Secrets.** Each is 32 random bytes and never typed or echoed, except the
   ntfy topic, which you need once to subscribe:

   ```sh
   for N in FEED_TOKEN ADMIN_TOKEN LISTEN_SALT NTFY_TOPIC; do
     V=$(openssl rand -hex 32)
     aws ssm put-parameter --name "/earbrief/$N" --type SecureString --value "$V" >/dev/null
     [ "$N" = NTFY_TOPIC ] && echo "subscribe the ntfy app to: $V"
     unset V
   done
   ```

   `--value` puts the value in that one command's argv on your laptop, which
   is fine for a value nobody has seen; never do it for one you paste.

5. **Push the first image.** In this repo:

   ```sh
   gh variable set AWS_DEPLOY_ROLE_ARN --body "$(cd ~/Repos/apps-infra && terraform output -json deploy_role_arns | jq -r .earbrief)"
   gh variable set BOX_INSTANCE_ID --body "$(cd ~/Repos/apps-infra && terraform output -raw box_instance_id)"
   gh workflow run image.yml --ref main && gh run watch
   ```

   `DEPLOY_TO_BOX` is still unset, so this only pushes.

6. **Install `deploy.sh` once.** The deploy document runs
   `/opt/earbrief/deploy.sh`, which every later deploy replaces from the image,
   but the first one has to be put there. Over
   `aws ssm start-session --target "$BOX"`:

   ```sh
   IMAGE=426433020884.dkr.ecr.us-east-1.amazonaws.com/earbrief-api:<sha from step 5>
   sudo -u earbrief env HOME=/opt/earbrief DOCKER_CONFIG=/opt/earbrief/.docker sh -c '
     docker pull -q "$0" >/dev/null && cid=$(docker create "$0") &&
     docker cp -q "$cid:/app/box/deploy-box.sh" /opt/earbrief/deploy.sh &&
     docker rm "$cid" >/dev/null && chmod 755 /opt/earbrief/deploy.sh' "$IMAGE"
   ```

7. **First deploy:**
   `gh variable set DEPLOY_TO_BOX --body true && gh workflow run image.yml --ref main && gh run watch`.
   The log ends with `shared Caddy reaches earbrief-api:8000 over edge` and
   `Deployed <sha>`.

8. **Caddy and DNS, together.**
   `aws ssm send-command --document-name shared-caddy-sync --instance-ids "$BOX"`,
   then in Cloudflare: peterho.dev, DNS, Records, Add record: type A, name
   `earbrief`, IPv4 `$(terraform output -raw box_public_ip)` ((the box's public IP) on
   2026-11-15), proxy **off** (grey cloud), TTL Auto. Then over SSM:
   `docker compose -p shared restart caddy`, so it requests the certificate now.

   ```sh
   dig +short A earbrief.peterho.dev @1.1.1.1
   curl -s -o /dev/null -w '%{http_code}\n' https://earbrief.peterho.dev/healthz   # 200
   ```

9. **Turn on the timers:** send `earbrief-sync` again. It now finds the deploy,
   enables the timers and lists them:
   `systemctl list-timers 'earbrief-*'` shows `earbrief-run`, `earbrief-check`
   and `earbrief-audio-sync`.

10. **Monitoring:** `aws ssm send-command --document-name shared-monitoring-sync
    --instance-ids "$BOX"` (the watchdog learns `earbrief-box`/`web`), then add
    `"earbrief"` to `live_apps` in `terraform.tfvars` and apply.

11. **Subscribe.** In your podcast app, add
    `https://earbrief.peterho.dev/feed.xml?t=<FEED_TOKEN>`, the token from
    `aws ssm get-parameter --name /earbrief/FEED_TOKEN --with-decryption --query Parameter.Value --output text`.

### The first morning

The box's database starts empty, so its first run finds every item the sources
currently carry. On 2026-11-22 that was 2,131 items. Normalize took them in
ingest order, spent the whole `LLM_TOKEN_CAP` (400,000 tokens) on old backlog,
and left the script nothing: `script: token cap reached ... no script`,
`status=failed stage=script`. Those tokens were also past the day's spend cap.

Since EAR-B24 the run normalizes the episode's 48-hour window first, newest
first, and stops while the token cap still has `SCRIPT_TOKEN_RESERVE` (50,000)
left and the day's spend cap still fits that plus `TTS_CHARACTER_RESERVE`
(8,000 characters): about 17 cents of the 33 at the box's rates. A first run, or the morning after an outage, publishes
with the normal limits and logs `normalize: ... stopping early`. The backlog it
skips is older than the window, so no later episode would use it either.

Priming by hand is no longer needed. If a backlog ever has to be normalized in
full, run normalize on its own with the limits raised for that run only. The
command keeps no reserve:

```sh
systemd-run --unit=earbrief-prime --collect runuser -u earbrief -- \
  env HOME=/opt/earbrief DOCKER_CONFIG=/opt/earbrief/.docker \
  docker compose -f /opt/earbrief/docker-compose.box.yml --profile jobs \
  run --rm --no-TTY -e LLM_TOKEN_CAP=1200000 worker python -m earbrief.normalize
journalctl -u earbrief-prime -f -o cat
```

`systemd-run` keeps the run off the SSM session, which would time out first.
It is not `earbrief-job@run`, so it publishes no `JobFailed` metric and cannot
trip the alarms.

**The episode date is the UTC date.** A run started after 19:00 ET (20:00 in
summer) makes the *next* morning's episode and spends against that day's cap,
so the 05:00 run that follows finds it already published and does nothing.
To see the first full morning, run before 19:00 ET, or count the morning
after next as the first real one.

## Day to day

`BOX` is the box's instance id. This repo keeps it as the GitHub variable
`BOX_INSTANCE_ID` (the deploy workflow reads the same one), so set it from
any shell in the repo, as `apps-admin` (`apps-view` cannot open a session):

```sh
export BOX=$(gh variable get BOX_INSTANCE_ID) AWS_PROFILE=apps-admin AWS_REGION=us-east-1
aws ssm start-session --target "$BOX"
```

On the box:

```sh
journalctl -u earbrief-job@run -n 30 --no-pager     # last line: status=published
systemctl list-timers 'earbrief-*' --all
systemctl start earbrief-job@run                    # (re)run today now; resumes where it stopped
sudo -u earbrief docker compose -f /opt/earbrief/docker-compose.box.yml logs --tail=50 web   # no cd: ssm-user cannot enter /opt/earbrief
```

First-episode jobs (EAR-59). The timer runs one a minute and the web service queues them only
with `FIRST_EPISODE_JOBS=1`. To read a job and run one by hand:

```sh
journalctl -u earbrief-job@first-episodes -n 30 --no-pager   # "jobs: nothing queued" is normal
sudo -u earbrief docker compose -f /opt/earbrief/docker-compose.box.yml --profile jobs run --rm jobs
```

A job's `status` is `queued`, `running`, `published`, `failed` or `skipped`, and `outcome`
names the failed stage, `timeout`, `stale`, `global_spend_cap` or `already_published`
(`select id, listener_id, status, outcome, episode_date from jobs order by id desc` in psql).
A failed job is not retried: the listener's episode comes with the next morning run. A run
printed `another episode build holds the lock` while the morning run is going: it tries again
next minute. After a morning run, check `morning_runs` has `finished_at` for the date, and that
the run's journal has no "did not get the episode-build lock" warning.

From the laptop: `aws s3 ls s3://earbrief-audio-426433020884/episodes/`.

**Rollback:** re-run the `earbrief-deploy` document with an older SHA (ECR
keeps three):
`aws ssm send-command --document-name earbrief-deploy --instance-ids "$BOX" --parameters ImageTag=<sha>`.
A migration is not rolled back.

**Changing a secret:** put the new value in SSM, then re-run the last image
workflow run (or any deploy). The timers pick up the new `.env` from then on.
