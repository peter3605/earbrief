#!/usr/bin/env bash
# The one way the loop's agents check their work. It runs what CI runs (lint, format,
# migrations, pytest, the email Worker's tests) against the loop's own database, with no
# provider keys, so nothing in it can call a paid model.
#
#   scripts/test.sh                                  everything
#   scripts/test.sh tests/test_rank.py -k follow_up  narrow the pytest step (skips the Worker's tests)
#   FRESH_DB=1 scripts/test.sh                       drop and recreate the loop database first
#   scripts/test.sh --shard N/M [pytest args]        one share of the suite (decision 0021). Shard 1
#                                                    also runs lint, format, migrations and the
#                                                    Worker's tests; run it first. See README.
#   RECORD_DURATIONS=1 scripts/test.sh --shard N/M   also merge per-file seconds into
#                                                    tests/durations.json
#
# CI=1 turns "skip: no database / no ffmpeg" into failures, as in CI, so a missing tool can never
# make the suite pass vacuously.
set -euo pipefail
cd "$(dirname "$0")/.."

unset LLM_API_KEY TTS_API_KEY LLM_PROVIDER TTS_PROVIDER LLM_FALLBACK_PROVIDER OPENAI_API_KEY \
  EARBRIEF_RECORD_REPLIES NTFY_TOPIC
export CI=1

shard_n=""; shard_m=""
if [ "${1:-}" = "--shard" ]; then
  # Validate before touching Docker. shards.py is stdlib only, so plain python3 is enough.
  [ "$#" -ge 2 ] || { echo "scripts/test.sh: --shard needs N/M" >&2; exit 2; }
  python3 scripts/shards.py "$2" >/dev/null || exit 2
  shard_n="${2%/*}"; shard_m="${2#*/}"
  shard_spec="$2"
  shift 2
fi

db_name=earbrief_loop
port="${POSTGRES_PORT:-5433}"
export DATABASE_URL="postgresql+psycopg://earbrief:earbrief@localhost:${port}/${db_name}"

for tool in uv docker ffmpeg ffprobe node; do
  command -v "$tool" >/dev/null || { echo "scripts/test.sh: $tool is not installed" >&2; exit 2; }
done

# One Postgres container serves both checkouts (docker-compose.yml names the project "earbrief"),
# and the loop gets a database of its own inside it, so loop migrations never reach the dev
# database that ~/Repos/earbrief uses.
compose=(docker compose -p earbrief -f docker-compose.yml)
if ! "${compose[@]}" exec -T db pg_isready -U earbrief >/dev/null 2>&1; then
  "${compose[@]}" up -d --wait db
fi
if [ "${FRESH_DB:-}" = 1 ]; then
  "${compose[@]}" exec -T db dropdb -U earbrief --if-exists "$db_name"
fi
exists=$("${compose[@]}" exec -T db psql -U earbrief -d earbrief -tAc \
  "SELECT 1 FROM pg_database WHERE datname = '${db_name}'")
if [ "$exists" != 1 ]; then
  "${compose[@]}" exec -T db createdb -U earbrief "$db_name"
fi

if [ -z "$shard_n" ]; then
  echo "== ruff check";  uv run ruff check .
  echo "== ruff format"; uv run ruff format --check .
  echo "== alembic";     uv run alembic upgrade head
  echo "== pytest";      uv run pytest "$@"
  if [ "$#" -eq 0 ]; then
    echo "== email worker"; (cd email-worker && node --test)
  fi
  echo "== all checks passed"
  exit 0
fi

if [ "$shard_n" = 1 ]; then
  echo "== ruff check";  uv run ruff check .
  echo "== ruff format"; uv run ruff format --check .
  echo "== alembic";     uv run alembic upgrade head
else
  head_rev=$(uv run alembic heads | awk '{print $1}')
  current=$(uv run alembic current | awk 'NR==1 {print $1}')
  if [ -z "$head_rev" ] || [ "$current" != "$head_rev" ]; then
    echo "scripts/test.sh: the loop database is not at the migration head; run shard 1 first" >&2
    exit 2
  fi
fi

files=()
while IFS= read -r f; do files+=("$f"); done < <(python3 scripts/shards.py "$shard_spec")
echo "== pytest (shard ${shard_n}/${shard_m}, ${#files[@]} files)"
if [ "${RECORD_DURATIONS:-}" = 1 ]; then
  export EARBRIEF_DURATIONS_OUT="$PWD/tests/durations.json"
fi
if [ "${#files[@]}" -eq 0 ]; then
  echo "shard ${shard_n}/${shard_m} has no files"
else
  uv run pytest "${files[@]}" "$@"
fi
if [ "$shard_n" = 1 ]; then
  echo "== email worker"; (cd email-worker && node --test)
fi
echo "== all checks passed"
