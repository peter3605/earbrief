# Staging check before each production deploy

Story: EAR-64. Decision: `docs/decisions/0022-staging-check-in-deploy.md`.

## Settings (SSM, read by `deploy.sh` only)

| Parameter | Meaning | Unset |
|---|---|---|
| `/earbrief/staging/DATABASE_URL` | The `earbrief_staging` database's URL. Its presence turns the check on. | No check; deploy as today. |
| `/earbrief/staging/FEED_TOKEN` | Staging's feed token, used by the probe. Required when the check is on. | Check fails: "missing from SSM". |

Production's `/earbrief/NTFY_TOPIC` is reused for the failure alert. `deploy.sh` reads the staging
parameters with `get-parameters-by-path --path /earbrief/staging` (not recursive) and renders them to
`/opt/earbrief/staging/.env` (mode 600) with the same `render_env` function, with its own required
list. Production's render of `/earbrief` is unchanged and does not include them.

## `box/docker-compose.staging.yml`

- `name: earbrief-staging`. Always run as
  `docker compose -f /opt/earbrief/docker-compose.staging.yml --project-directory /opt/earbrief/staging --env-file /opt/earbrief/staging/.env`,
  so neither interpolation nor `env_file` can read production's `/opt/earbrief/.env`.
- Image `${EARBRIEF_IMAGE:?}` (the SHA being deployed), `env_file: .env` relative to the project
  directory, and in `environment` (which beats `env_file`): `DATABASE_URL: ${DATABASE_URL:?}`,
  `LLM_PROVIDER: fake`, `TTS_PROVIDER: fake`, `LLM_FALLBACK_PROVIDER: ""`, `LOCAL_SEGMENT: "off"`,
  `NTFY_TOPIC: ""`, `EARBRIEF_STAGING: "1"`, `PUBLIC_BASE_URL: http://localhost:8000`,
  `AUDIO_DIR: /data/audio`, `DAILY_SPEND_CAP_CENTS: "10000"` (each check starts from an empty
  database, so it ingests the feeds' whole backlog and the fake usage prices over the ordinary cap;
  nothing is spent). No other provider settings.
- Services: `reset` (`python -m earbrief.staging reset`), `migrate` (`alembic upgrade head`),
  `worker` (`worker`), `web` (`web`, `PORT=8000`). The one-shot services sit behind a profile so
  `up` starts only `web`. There is no `alert` service: the alert must work even when the staging
  `.env` could not be rendered (see step 6), so it does not go through this compose file.
- No `container_name` on any service; not on the `edge` network (default project network only).
- Audio in a named volume `staging-audio` at `/data/audio` for `reset`, `worker` and `web`. The image
  creates `/data/audio` owned by uid 10001, so a fresh volume is writable.

## `python -m earbrief.staging` (`src/earbrief/staging.py`)

- pgvector lives in the staging database's `extensions` schema, on its `search_path`, not in
  `public`: only an `rds_superuser` can create it on RDS, so the reset must not drop it.
- `reset`: refuses (exit 2, no database touched) unless `EARBRIEF_STAGING=1` and the database name
  in `DATABASE_URL` ends with `_staging`. Then `DROP SCHEMA public CASCADE; CREATE SCHEMA public;`
  in one transaction, and deletes everything under `AUDIO_DIR`. Prints one line, never the URL.
- `probe --date D [--base-url http://localhost:8000]`: retries `/healthz` for up to 60 s; then
  fetches `/feed.xml?t=$FEED_TOKEN` (token from the environment, never printed or logged) and
  requires an `<item>` for `D` whose enclosure URL answers 200 with an audio content type and a
  non-empty body. Exit 0 and `staging probe: ok <date>`; else exit 1 and one line saying which check
  failed. URLs it prints have the token removed.
- `alert --sha SHA --step STEP`: one ntfy push, "earbrief staging check failed at STEP for SHA.
  Production was not deployed." via `guards.notify`. Exit 0 if sent, 2 without `NTFY_TOPIC`, 1 if
  the push failed. Never blocks the deploy's own failure exit.

## `deploy.sh`, step 0b (after extraction, before step 1)

1. If `/earbrief/staging` has no `DATABASE_URL`: print `staging: not configured (no
   /earbrief/staging/DATABASE_URL); deploying without a check` and go on to step 1. An SSM read
   error is a failure, not "not configured".
2. If `/opt/earbrief/staging/SKIP_ONCE` exists: delete it, print a loud `STAGING CHECK SKIPPED`
   banner, go on to step 1.
3. `mkdir -p /opt/earbrief/staging`; render its `.env`; append `EARBRIEF_IMAGE`.
4. `run --rm reset`, `run --rm migrate`, `run --rm worker` (its last line must be
   `status=published` and the exit 0), `up -d --wait web`, `exec -T web python -m earbrief.staging
   probe --date <the run's date>`. The run's date is today in UTC, as the worker's default; pass it
   explicitly to both the worker and the probe.
5. Always, pass or fail: `down -v --remove-orphans` for the staging project (web stopped, audio
   volume removed).
6. On any failure in 3-4: print the step and the worker's last 40 lines; if the step is `web` or
   `probe`, print `logs --tail=80 web` before the `down`; send the alert with
   `docker run --rm -e NTFY_TOPIC "$IMAGE" python -m earbrief.staging alert --sha ... --step ...`
   (production `NTFY_TOPIC` exported only into that command's environment, passed by name, no
   value on the command line; no staging `.env` needed), and `fail "staging check failed at <step>; production untouched"`.
   An alert failure is printed and does not change the outcome.
7. Each staging command runs under `timeout` (the worker 600 s, the rest 180 s).

`AWS_REGION` (default `us-east-1`, the box's role supplies none) is exported in `main` before
step 0b, so every SSM read in the script has a region.

Nothing in step 0b writes `/opt/earbrief/.env`, runs a production compose command, or touches
production's database. The deploy lock already covers it.

## `image.yml`

- PR `build` job: validate `docker-compose.staging.yml` the same way as the box file (renders with a
  placeholder `.env`, refuses without `DATABASE_URL`), and shellcheck stays on `deploy-box.sh`.
- `push` job: the wait deadline goes from 960 s to 1860 s, matching the document's new 1800 s.
