#!/usr/bin/env bash
# Re-records the script-regression replies from the live provider (EAR-B5, README "Script
# regression"). It is the only paid model call the loop may make: a few cents, bounded by the
# test's token cap. Use it only in a task that changes what is sent to the script or judge
# model; replay in scripts/test.sh fails until the replies are re-recorded.
#
# The provider keys come from .env, which install.sh copied from ~/Repos/earbrief. Agents never
# read .env; this script loads it into its own environment only.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "scripts/record-replies.sh: no .env with provider keys here. Log it under Needs Peter." >&2
  exit 2
fi
set -a
# .env is created per machine and is not in the repo, so shellcheck cannot follow it
# shellcheck disable=SC1091
. ./.env
set +a

# --missing-only keeps every recorded reply the new prompts still match and pays only for the
# rest (docs/specs/record-missing-only.md). Without it, every call is re-recorded live.
export EARBRIEF_RECORD_REPLIES=1
if [ "${1:-}" = "--missing-only" ]; then
  shift
  export EARBRIEF_RECORD_REPLIES=missing
fi
export DATABASE_URL="postgresql+psycopg://earbrief:earbrief@localhost:${POSTGRES_PORT:-5433}/earbrief_loop"
uv run pytest -m script_regression "$@"
