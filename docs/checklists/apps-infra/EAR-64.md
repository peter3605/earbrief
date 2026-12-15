# apps-infra change for EAR-64: staging check before each production deploy

**What it enables:** every deploy first runs one fake-provider morning on the new image against a
separate `earbrief_staging` database, and deploys production only if that run publishes and the
feed serves the episode (decision 0022, `docs/specs/staging.md`). A failure leaves production on
the previous image and sends an ntfy push to production's topic.

**Until it is applied:** nothing changes. With no `/earbrief/staging/DATABASE_URL`, `deploy.sh`
prints `staging: not configured ...` and deploys exactly as before.

**No IAM change is needed:** the box role already reads `parameter/earbrief/*`, which covers
`/earbrief/staging/*`. No change to `box/earbrief-job.sh`, the timers, Caddy or backups either.

## Order

Do them in this order. Step 4 switches the check on, so everything it needs must exist first.

1. Merge and deploy EAR-64 as usual. Its log shows `staging: not configured`.
2. Raise the deploy document's timeout (below), `terraform apply`. The workflow already waits
   1860 s; the document must allow the check (worker up to 600 s) plus the production deploy.
3. Create the staging login and database, and check that it can create `vector` (below).
4. Write `/earbrief/staging/FEED_TOKEN`, then `/earbrief/staging/DATABASE_URL` last (below).
5. Deploy again (re-run the latest `image` workflow on `main`, or merge anything). Check below.

## 2. Patch: `deploy.tf`

```diff
       inputs = {
-        timeoutSeconds = "900"
+        # earbrief's deploy runs a staging morning first (earbrief EAR-64): up to
+        # ~15 min of staging plus the production steps. Its workflow waits 1860 s.
+        timeoutSeconds = "1800"
```

1800 s covers a normal staged deploy with plenty to spare (a fake-provider morning takes a minute
or two). The staging timeouts add up to 1500 s in the worst case, and production's own steps have no
timeout, so if you want margin for both being slow at once, use 2400 and raise the workflow's wait
in `.github/workflows/image.yml` to match (it is 1860 s now).

This is the shared `for_each` document, so concertFinder's and edgefinder's deploys get the longer
ceiling too; that only matters if one hangs. If you'd rather not, make the value per app (a map
lookup on `each.key`, 1800 for earbrief, 900 for the rest).

```sh
cd ~/Repos/apps-infra && AWS_PROFILE=apps-admin terraform plan   # expect one in-place update per *-deploy document
AWS_PROFILE=apps-admin terraform apply
```

## 3. Staging login and database

`scripts/create-app-db.sh` refuses names with `_` and writes `/<app>/DATABASE_URL`, which is the
wrong path, so this is its SQL by hand. `staging reset` refuses any database whose name does not
end in `_staging`, so the name matters.

Terminal 1: `cd ~/Repos/apps-infra && AWS_PROFILE=apps-admin scripts/db-tunnel.sh`

Terminal 2: save this as a scratch file (not in either repo) and run it with
`AWS_PROFILE=apps-admin bash <file>` from `~/Repos/apps-infra`. It uses the same helpers as
`create-app-db.sh` and keeps the password out of argv.

```bash
set -euo pipefail
. scripts/lib/common.sh
require_admin; require_docker; require_tunnel
host=$(rds_address)
PGUSER=$(rds_master_user); PGPASSWORD=$(rds_master_password); PGDATABASE=postgres
export PGUSER PGPASSWORD PGDATABASE
require_rds_on_tunnel
password=$(openssl rand -hex 24)

pg_docker psql -X -q -v ON_ERROR_STOP=1 >/dev/null <<SQL
SET createrole_self_grant = 'set';
CREATE ROLE earbrief_staging WITH LOGIN PASSWORD '${password}' CONNECTION LIMIT 5;
GRANT earbrief_staging TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;
CREATE DATABASE earbrief_staging OWNER earbrief_staging;
SET ROLE earbrief_staging;
REVOKE ALL ON DATABASE earbrief_staging FROM PUBLIC;
RESET ROLE;
SQL

# The check drops the public schema each time, and with it the vector extension, so migration
# 0001 recreates it as this login on every deploy. pgvector is a trusted extension, so the
# database owner may create it; this proves it now rather than on the first deploy.
PGUSER=earbrief_staging PGPASSWORD=$password PGDATABASE=earbrief_staging \
  pg_docker psql -X -tA -v ON_ERROR_STOP=1 <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
SELECT current_user || '@' || current_database() || ' vector ' || extversion FROM pg_extension WHERE extname = 'vector';
SQL

umask 077
work=$(mktemp -d)
printf '{"Name":"/earbrief/staging/DATABASE_URL","Value":"postgres://earbrief_staging:%s@%s:5432/earbrief_staging?sslmode=require","Type":"SecureString","Tier":"Standard"}\n' \
  "$password" "$host" > "$work/db.json"
echo "staging login ok; DATABASE_URL input is $work/db.json (step 4)"
```

It should print `earbrief_staging@earbrief_staging vector <version>`. If `CREATE EXTENSION` is
refused, stop: the check would fail at `migrate` on every deploy. Tell the loop rather than granting
`rds_superuser`.

## 4. SSM parameters (FEED_TOKEN first, DATABASE_URL last)

```sh
umask 077; f=$(mktemp)
printf '{"Name":"/earbrief/staging/FEED_TOKEN","Value":"%s","Type":"SecureString","Tier":"Standard"}\n' "$(openssl rand -hex 24)" > "$f"
AWS_PROFILE=apps-admin aws ssm put-parameter --cli-input-json "file://$f" >/dev/null && rm -f "$f"

# the file step 3 printed; this one switches the check on
AWS_PROFILE=apps-admin aws ssm put-parameter --cli-input-json "file://<work>/db.json" >/dev/null && rm -rf <work>
```

The staging FEED_TOKEN is not production's and never leaves the box; any random value works.

## 5. Check

- The `image` workflow's deploy log shows, before step 1: render, reset, migrate, the worker's
  `status=published`, `staging probe: ok <date>`, then `down`, then production's steps as before.
  The whole deploy takes a few minutes longer.
- `docker ps -a` on the box shows no `earbrief-staging-*` containers left, and
  `docker volume ls` no `earbrief-staging_staging-audio`.
- Once, deliberately, see a failure: through the tunnel as master run
  `ALTER ROLE earbrief_staging NOLOGIN;`, then deploy. Expect the workflow to fail with
  `staging check failed at reset; production untouched`, an ntfy push to arrive, and
  `docker inspect earbrief-api --format '{{.Config.Image}}'` on the box to still show the previous
  tag. Then `ALTER ROLE earbrief_staging LOGIN;` and deploy again.

## Turning it off, or skipping once

- Off: `AWS_PROFILE=apps-admin aws ssm delete-parameter --name /earbrief/staging/DATABASE_URL`.
  The next deploy behaves as before EAR-64.
- One deploy only (live feeds empty, staging database down, a fix must ship): on the box,
  `sudo -u earbrief touch /opt/earbrief/staging/SKIP_ONCE`. The next deploy prints a banner, skips
  the check and deletes the file. `docs/shared-box.md`, "Staging check", has the rest.
