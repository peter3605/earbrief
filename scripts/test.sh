#!/usr/bin/env bash
# The one way the loop's agents check their work. It runs what CI runs (lint, format,
# migrations, pytest, the email Worker's tests) against the loop's own database, with no
# provider keys, so nothing in it can call a paid model.
#
#   scripts/test.sh                                  everything
#   scripts/test.sh tests/test_rank.py -k follow_up  narrow the pytest step (skips the Worker's tests)
#   FRESH_DB=1 scripts/test.sh                       drop and recreate the loop database first
#
# CI=1 turns "skip: no database / no ffmpeg" into failures, as in CI, so a missing tool can never
# make the suite pass vacuously.
set -euo pipefail
cd "$(dirname "$0")/.."

unset LLM_API_KEY TTS_API_KEY LLM_PROVIDER TTS_PROVIDER LLM_FALLBACK_PROVIDER OPENAI_API_KEY \
  EARBRIEF_RECORD_REPLIES NTFY_TOPIC
export CI=1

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

echo "== ruff check";  uv run ruff check .
echo "== ruff format"; uv run ruff format --check .
echo "== alembic";     uv run alembic upgrade head
echo "== pytest";      uv run pytest "$@"
if [ "$#" -eq 0 ]; then
  echo "== email worker"; (cd email-worker && node --test)
fi
echo "== all checks passed"
