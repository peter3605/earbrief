# 0021: Split the local suite into file shards balanced by recorded durations

Date: 2026-12-06. Story: EAR-69.

## Context

The suite (about 2,300 tests) no longer finishes inside an agent's 10-minute foreground call. Since
2026-12-05 a green CI run has stood in for a full local run, and CI cancels in-progress runs, so
commits in between were never checked. Peter ruled out new dependencies (no pytest-xdist).

## Decision

- `scripts/test.sh --shard N/M` runs shard N of M. The unit is a test file (`tests/test_*.py`),
  never a single test, so module- and session-scoped fixtures behave as in a full run.
- Files are assigned by a pure function in `scripts/shards.py`: greedy longest-first onto the
  lightest shard, ties broken by path, so the split is deterministic for a given file list and
  weights.
- Weights are seconds from a checked-in `tests/durations.json` (per file, recorded from real local
  runs). A file without a recorded duration is weighted from its size, using the median seconds
  per byte of the recorded files, so a new test file never needs a recording to be assigned.
- Shard 1 also runs ruff, the format check, `alembic upgrade head` and the email Worker's tests.
  Other shards only check that the database is already at the migration head and stop with a
  clear message if not ("run shard 1 first"), so a full run is shard 1 then the others.
- The default M is the smallest that keeps every shard under about 7 minutes on Peter's MacBook Air,
  leaving margin under the 10-minute cap for load. It is written in one place (`scripts/shards.py`)
  and quoted in README and CLAUDE.md rule 14.
- CI keeps running the whole suite in one job; it does not shard.

## Why not

- pytest-xdist: a new dependency, and parallel runs would share one database.
- Splitting by test node id: breaks module-scoped fixtures and makes the union check heavier.
- Marking slow tests and skipping them locally: narrows the suite, which is Peter's call.
