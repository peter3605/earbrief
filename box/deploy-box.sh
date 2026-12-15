#!/usr/bin/env bash
# Deploy earbrief on the shared apps box.
#
# Installed on the box as /opt/earbrief/deploy.sh. apps-infra's
# `earbrief-deploy` SSM document runs it as the `earbrief` system user with
#
#   IMAGE=426433020884.dkr.ecr.us-east-1.amazonaws.com/earbrief-api:<git sha>
#   HOME=/opt/earbrief  DOCKER_CONFIG=/opt/earbrief/.docker
#
# The repository is private, so there is no git checkout on the box. This
# script and docker-compose.box.yml are COPYd into the image at /app/box/. A
# deploy first pulls IMAGE, copies both out of it into /opt/earbrief and re-runs
# itself from that copy, so the deploy logic, the compose file and the code
# always come from one commit. A rollback is the same document with an older
# SHA (ECR keeps the last three images). Same pattern as edgefinder-v2.
#
# Then, from the extracted copy:
#  0b. staging check, only when SSM has /earbrief/staging/DATABASE_URL (EAR-64,
#      decision 0022): one fake-provider morning on this image against the
#      earbrief_staging database, and a probe of its feed. A failure sends an
#      ntfy push and stops here, before step 1: production is untouched.
#   1. render /opt/earbrief/.env from SSM /earbrief/<NAME>
#   2. record the image in .env, so `docker compose ps/logs` and the timers work
#   3. alembic upgrade head, one-shot on the new image
#   4. worker --dry-run on the new image: providers, ffmpeg, allowlist, database
#   5. up -d --wait: replace the web container and wait for /healthz
#   6. prove the edge hop: the shared Caddy fetches /healthz by container name
#
# Steps 0b-4 fail before the running container is touched, so a missing secret,
# a failed migration or a broken configuration stops the deploy with the old
# web still serving. The worker is not a long-running container: the next
# morning's timer runs whatever image .env names, so step 2 is what moves it.
#
# No AWS credentials reach a container and none are handled here. The instance
# role (IMDSv2, hop limit 1) is reachable from this host process only.
#
# One-time install before the first deploy: docs/shared-box.md.
set -euo pipefail

# The body is one function called on the last line, so bash has parsed all of
# it before step 0 replaces this file on disk.
main() {
    local app_dir=${APP_DIR:-/opt/earbrief}
    local param_path=${PARAM_PATH:-/earbrief}
    cd "$app_dir"

    # The instance profile supplies credentials but no region. Exported here so
    # every SSM read in the script (the staging check's included) has one.
    export AWS_REGION=${AWS_REGION:-us-east-1}

    fail() {
        printf '\n\033[31mDEPLOY FAILED\033[0m: %s\n\n' "$1" >&2
        exit 1
    }

    [ -n "${IMAGE:-}" ] || fail "IMAGE is not set. Run this through the earbrief-deploy SSM document"

    # The SSM document's allowedPattern already limits the tag to a hex SHA.
    # Checked again here because it reaches docker and a file below.
    local sha=${IMAGE##*:}
    [[ $sha =~ ^[0-9a-f]{7,40}$ ]] || fail "IMAGE tag '$sha' is not a git SHA"
    [[ $IMAGE == */earbrief-api:"$sha" ]] ||
        fail "IMAGE '$IMAGE' is not the earbrief-api repository"

    # The worker writes episodes here as uid 10001 (the image's user). Created
    # by the one-time install as root; a deploy cannot fix its owner.
    [ -d "$app_dir/audio" ] || fail "$app_dir/audio does not exist (docs/shared-box.md, one-time install)"
    [ "$(stat -c %u "$app_dir/audio")" = 10001 ] ||
        fail "$app_dir/audio is not owned by uid 10001, so the worker cannot write episodes"

    # One deploy at a time: two would share one .env and one compose project.
    # The fd survives the exec below, so the lock covers both halves.
    if [ -z "${EB_DEPLOY_LOCKED:-}" ]; then
        exec 9>"$app_dir/.deploy.lock"
        flock -w 600 9 || fail "another deploy held the lock for 10 minutes"
        export EB_DEPLOY_LOCKED=1
    fi

    # --- 0. Pull, extract this commit's deploy files, re-run from them -------
    if [ "${EB_DEPLOY_EXTRACTED:-}" != "$sha" ]; then
        echo "==> pulling $IMAGE"
        docker pull --quiet "$IMAGE" >/dev/null || fail "could not pull $IMAGE"

        echo "==> extracting deploy files from the image"
        local staging cid
        staging=$(mktemp -d "$app_dir/.box.XXXXXX")
        cid=$(docker create "$IMAGE") || fail "could not create a container from $IMAGE"
        if ! docker cp --quiet "$cid:/app/box/." "$staging/"; then
            docker rm "$cid" >/dev/null 2>&1 || true
            rm -rf "$staging"
            fail "$IMAGE has no /app/box (built before EAR-16?)"
        fi
        docker rm "$cid" >/dev/null
        local f
        for f in deploy-box.sh docker-compose.box.yml docker-compose.staging.yml; do
            [ -s "$staging/$f" ] || { rm -rf "$staging"; fail "$IMAGE is missing /app/box/$f"; }
        done
        chmod 755 "$staging/deploy-box.sh"
        chmod 644 "$staging/docker-compose.box.yml" "$staging/docker-compose.staging.yml"
        # rename(2) within one filesystem: each file is replaced whole, and
        # this running copy keeps its own inode.
        mv -f "$staging/docker-compose.box.yml" "$app_dir/docker-compose.box.yml"
        mv -f "$staging/docker-compose.staging.yml" "$app_dir/docker-compose.staging.yml"
        mv -f "$staging/deploy-box.sh" "$app_dir/deploy.sh"
        rm -rf "$staging"

        export EB_DEPLOY_EXTRACTED=$sha
        exec "$app_dir/deploy.sh" "$@"
    fi

    local compose=(docker compose -f "$app_dir/docker-compose.box.yml")

    # --- 0b. Staging check ---------------------------------------------------
    # Nothing in this step writes /opt/earbrief/.env, runs a production compose
    # command or touches production's database (docs/specs/staging.md).
    staging_check "$app_dir" "$param_path" "$sha"

    # --- 1. .env from SSM --------------------------------------------------
    echo "==> rendering .env from SSM $param_path"
    render_env "$app_dir/.env" "$param_path" \
        DATABASE_URL LLM_API_KEY TTS_API_KEY FEED_TOKEN ADMIN_TOKEN LISTEN_SALT NTFY_TOPIC

    # --- 2. Record the image -------------------------------------------------
    printf "EARBRIEF_IMAGE='%s'\n" "$IMAGE" >> "$app_dir/.env"

    # --- 3. Migrate ----------------------------------------------------------
    # Postgres runs each alembic migration in a transaction, so a failure
    # leaves the schema at the last migration that succeeded.
    echo "==> alembic upgrade head"
    "${compose[@]}" --profile oneshot run --rm oneshot ||
        fail "alembic upgrade head failed. The previous web is still serving"

    # --- 4. The morning run's own preflight ------------------------------------
    # The same checks a real run starts with (providers, ffmpeg and ffprobe,
    # the source allowlist) plus a database round-trip. Runs no stage and
    # spends nothing. A deploy that would fail at 05:00 fails now instead.
    echo "==> worker --dry-run"
    "${compose[@]}" --profile oneshot run --rm oneshot worker --dry-run ||
        fail "worker --dry-run failed (output above). The previous web is still serving"

    # --- 5. Replace the web container ------------------------------------------
    echo "==> starting web"
    if ! "${compose[@]}" up -d --wait --wait-timeout 180 web; then
        "${compose[@]}" ps >&2 || true
        "${compose[@]}" logs --tail=80 web >&2 || true
        fail "earbrief-api did not become healthy"
    fi

    # --- 6. The edge hop -----------------------------------------------------
    # The shared Caddy proxies earbrief.peterho.dev to earbrief-api:8000 over
    # `edge`. Asking that container to fetch /healthz by the same name proves
    # what the healthcheck cannot: a wrong container_name, or a container off
    # `edge`, fails here. caddy:2 is Alpine, so busybox wget is in it.
    echo "==> probing earbrief-api:8000 from the shared Caddy over edge"
    local ok='' attempt
    for attempt in $(seq 1 12); do
        if docker exec shared-caddy wget -q -O /dev/null -T 10 \
            http://earbrief-api:8000/healthz 2>/dev/null; then
            ok=1
            break
        fi
        [ "$attempt" -lt 12 ] && sleep 5
    done
    if [ -z "$ok" ]; then
        # Status only. Caddy's logs carry every site's client IPs, and this
        # output lands in a workflow log.
        docker ps -a --filter name='^shared-caddy$' --format '{{.Names}} {{.Status}}' >&2 || true
        "${compose[@]}" ps >&2 || true
        fail "the shared Caddy cannot reach earbrief-api:8000/healthz over the edge network"
    fi
    printf '\033[32m  ok\033[0m  shared Caddy reaches earbrief-api:8000 over edge\n'

    printf '\n\033[32mDeployed %s\033[0m\n' "$sha"
}

# One fake-provider morning on this image against the staging database, then a
# probe of its feed. Returns normally when staging is not configured, is skipped,
# or passed; otherwise sends the alert and fails the deploy (EAR-64).
staging_check() {
    local app_dir=$1 param_path=$2 sha=$3
    local stg_dir="$app_dir/staging" stg_path="$param_path/staging"

    # An SSM read error is a failure, not "not configured".
    local names
    names=$(aws ssm get-parameters-by-path --path "$stg_path" \
        --query 'Parameters[].Name' --output text) ||
        fail "could not read SSM $stg_path (check the instance role)"
    if [[ " ${names//$'\t'/ } " != *" $stg_path/DATABASE_URL "* ]]; then
        echo "staging: not configured (no $stg_path/DATABASE_URL); deploying without a check"
        return 0
    fi

    if [ -e "$stg_dir/SKIP_ONCE" ]; then
        rm -f "$stg_dir/SKIP_ONCE"
        printf '\n\033[33m================================================\n'
        printf ' STAGING CHECK SKIPPED (SKIP_ONCE was set; now deleted)\n'
        printf ' Deploying %s without a staging run.\n' "$sha"
        printf '================================================\033[0m\n\n'
        return 0
    fi

    local run_date step='' log
    run_date=$(date -u +%F)
    log=$(mktemp "$app_dir/.staging.XXXXXX")
    # shellcheck disable=SC2064  # expand now: $log is local to this function
    trap "rm -f '$log'" EXIT
    local scompose=(docker compose -f "$app_dir/docker-compose.staging.yml"
        --project-directory "$stg_dir" --env-file "$stg_dir/.env" --profile oneshot)

    echo "==> staging check on $sha (date $run_date)"
    mkdir -p "$stg_dir"
    # A subshell: render_env's `fail` exits it, and the alert below still runs.
    if ! (render_env "$stg_dir/.env" "$stg_path" DATABASE_URL FEED_TOKEN) ||
        ! printf "EARBRIEF_IMAGE='%s'\n" "$IMAGE" >> "$stg_dir/.env"; then
        step=render
    fi

    # staging_step <step> <seconds> <docker compose args...>
    staging_step() {
        local name=$1 limit=$2
        shift 2
        echo "==> staging: $name"
        if timeout "$limit" "${scompose[@]}" "$@" > "$log" 2>&1; then
            tail -n 3 "$log"
            return 0
        fi
        step=$name
        echo "staging step $name failed; last 40 lines:" >&2
        tail -n 40 "$log" >&2
        return 1
    }

    if [ -z "$step" ]; then
        if staging_step reset 180 run --rm -T reset &&
            staging_step migrate 180 run --rm -T migrate &&
            staging_step worker 600 run --rm -T worker worker --date "$run_date"; then
            :
        fi
    fi
    if [ -z "$step" ]; then
        # Its last line is the outcome: exit 0 alone is not enough.
        if [ "$(tr -d '\r' < "$log" | grep -v '^$' | tail -n 1)" != "status=published" ]; then
            step=worker
            echo "the staging worker did not print status=published; last 40 lines:" >&2
            tail -n 40 "$log" >&2
        fi
    fi
    if [ -z "$step" ]; then
        if staging_step web 180 up -d --wait --wait-timeout 120 web &&
            staging_step probe 180 exec -T web python -m earbrief.staging probe \
                --date "$run_date"; then
            :
        fi
    fi

    # A web that never got healthy or a failed probe: its logs go with the down.
    if [ "$step" = web ] || [ "$step" = probe ]; then
        echo "staging web logs (last 80 lines):" >&2
        timeout 60 "${scompose[@]}" logs --no-color --tail=80 web >&2 || true
    fi

    # Always, pass or fail: stop the staging web and remove its audio volume.
    echo "==> staging: down"
    timeout 180 "${scompose[@]}" down -v --remove-orphans > "$log" 2>&1 ||
        { echo "warning: staging down failed" >&2; tail -n 20 "$log" >&2; }

    if [ -z "$step" ]; then
        printf '\033[32m  ok\033[0m  staging check passed\n'
        trap - EXIT
        rm -f "$log"
        return 0
    fi

    # The topic goes to the alert container by name, never as a value in argv.
    local topic
    if topic=$(aws ssm get-parameter --name "$param_path/NTFY_TOPIC" --with-decryption \
        --query Parameter.Value --output text 2>/dev/null) && [ -n "$topic" ]; then
        # docker run, not compose: it must work with no staging .env (render failed).
        NTFY_TOPIC=$topic timeout 180 docker run --rm -e NTFY_TOPIC "$IMAGE" \
            python -m earbrief.staging alert --sha "$sha" --step "$step" ||
            echo "warning: the staging alert was not sent" >&2
    else
        echo "warning: could not read $param_path/NTFY_TOPIC; no alert sent" >&2
    fi
    fail "staging check failed at $step; production untouched"
}

# Render <env file> from every parameter directly under <path>, one KEY='value'
# line each, failing unless every name after <path> is present. Values are never
# printed.
render_env() {
    local env_file=$1 path=$2
    shift 2
    # Without any of these a service is broken in a way the deploy cannot
    # otherwise see: no database; no model or voice; a feed that 404s; an
    # admin page nobody can open; listens never logged (LISTEN_SALT); the
    # 06:00 check exiting 2 (NTFY_TOPIC).
    # The caller passes the list: production's, or the staging check's two.
    local required=("$@")


    local raw
    raw=$(aws ssm get-parameters-by-path \
        --path "$path" \
        --with-decryption \
        --query 'Parameters[].[Name,Value]' \
        --output text) || fail "could not read SSM $path (check the instance role)"
    [ -n "$raw" ] || fail "no parameters under SSM $path (docs/shared-box.md, settings)"

    # Same directory as the target, so the final mv is an atomic rename.
    local tmp
    tmp=$(mktemp "$(dirname "$env_file")/.env.XXXXXX")
    chmod 600 "$tmp"
    # shellcheck disable=SC2064  # expand now: $tmp is local to this function
    trap "rm -f '$tmp'" EXIT

    {
        echo "# Generated by deploy.sh from SSM $path. Do not edit by hand:"
        echo "# the next deploy overwrites it. Change a value in SSM and redeploy."
    } > "$tmp"

    local name value key seen=" "
    while IFS=$'\t' read -r name value; do
        [ -n "$name" ] || continue
        key=${name##*/}
        [[ $key =~ ^[A-Z_][A-Z0-9_]*$ ]] ||
            fail "SSM parameter $name is not a valid environment variable name"
        # Single quotes are the one encoding docker compose's env_file and its
        # ${VAR} interpolation both read literally. A value holding one cannot
        # be carried, so it is refused by name rather than mangled.
        case "$value" in
            *"'"*) fail "the value of $key contains a single quote, which .env cannot carry" ;;
        esac
        printf "%s='%s'\n" "$key" "$value" >> "$tmp"
        seen="$seen$key "
    done <<< "$raw"

    local missing=() k
    for k in "${required[@]}"; do
        [[ $seen == *" $k "* ]] || missing+=("$k")
    done
    [ ${#missing[@]} -eq 0 ] ||
        fail "missing from SSM $path: ${missing[*]} (docs/shared-box.md, settings)"

    mv -f "$tmp" "$env_file"
    trap - EXIT
    printf 'rendered %s from %s\n' "$env_file" "$path"
}

main "$@"
