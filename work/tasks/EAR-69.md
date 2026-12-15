# EAR-69: Split scripts/test.sh into shards that each finish in under 10 minutes

Story: https://www.notion.so/42e074d920fe819aababe47108cb58fd
Depends on: none

## Goal
A full local check becomes possible again: `scripts/test.sh --shard N/M` runs one share of the
suite, each share finishes in under 10 minutes, and together the shards run every test exactly once.

## Context to read
- `docs/decisions/0021-test-shards.md`: the contract below, and why.
- `scripts/test.sh`: the script you extend. Keep its current behaviour for no arguments and for
  plain pytest arguments exactly as it is today.
- `pyproject.toml`, `[tool.pytest.ini_options]`: `testpaths = ["tests"]` and the default `-m`.
- `.github/workflows/ci.yml`: CI runs the whole suite unsharded; do not change it.
- `CLAUDE.md`, "Rules for every agent in the loop", rule 14.
- `README.md`, "Development" (line ~168): where the new commands are documented.

## What to build

1. **`scripts/shards.py`** (stdlib only, importable from tests and runnable as a script):
   - `DEFAULT_SHARDS`: the default M (see step 4).
   - `test_files(root) -> list[str]`: every `tests/test_*.py`, as repo-relative paths, sorted.
     (Recurse if subdirectories of `tests/` ever hold test files; skip `fixtures/` and `__pycache__`.)
   - `load_weights(path, files) -> dict[str, float]`: seconds from `tests/durations.json`; a file
     with no entry (or a missing/unreadable JSON file) is weighted by its size in bytes times the
     median seconds-per-byte of the recorded files (if none are recorded, size alone).
   - `assign(files, weights, m) -> list[list[str]]`: greedy longest-first onto the currently
     lightest shard, ties broken by path. Pure and deterministic. Every file in exactly one shard.
     `m` must be ≥ 1; a shard may be empty when m exceeds the file count.
   - CLI: `python scripts/shards.py N/M` prints shard N's files, one per line. Malformed or
     out-of-range `N/M` (N < 1, N > M, M < 1, not integers) exits 2 with a message on stderr.
   - A way to record durations: when `scripts/test.sh` runs with `RECORD_DURATIONS=1`, per-file
     total durations (setup + call + teardown) from that pytest run are merged into
     `tests/durations.json` (existing entries for other files are kept; rounded to 0.1 s; keys
     sorted). Implement the collection as a small hook in `tests/conftest.py` that is inert unless
     an environment variable names the output file. No plugin package, no new dependency.
2. **`scripts/test.sh --shard N/M`**:
   - Validates `N/M` through `scripts/shards.py` (exit 2 on bad input, before touching Docker).
   - Shard 1: ruff check, ruff format check, `alembic upgrade head`, pytest on its files, then the
     email Worker's tests.
   - Shards 2..M: no ruff, no Worker tests; check that `alembic current` is at head and, if not,
     stop with `scripts/test.sh: the loop database is not at the migration head; run shard 1
     first` (exit 2). Then pytest on its files.
   - Extra arguments after `--shard N/M` pass through to pytest (e.g. `-x`).
   - Ends with `== all checks passed` on success, like today; before pytest, prints
     `== pytest (shard N/M, K files)`.
   - An empty shard prints that it has no files and still passes.
3. **`tests/test_shards.py`**:
   - The union test: for every M from 1 to 8 (and `DEFAULT_SHARDS`), the shards' files are
     disjoint and their union equals the set of files pytest collects tests from. Get pytest's list
     with `uv run pytest --collect-only -q` in a subprocess (or `python -m pytest` with
     `sys.executable`) on `tests/`, and reduce node ids to file paths. Each collected test then
     runs in exactly one shard. The default `-m 'not script_regression'` must not hide a file that
     only holds script-regression tests from the comparison: compare against collection with
     `-m ''` or `-p no:...` as needed, and say which in the test docstring.
   - Unit tests of `assign` (determinism, balance on a known example, ties, m > files) and of
     `load_weights` (missing file, unrecorded file by size).
   - CLI exit 2 on bad `N/M` for `scripts/shards.py` (subprocess; do not call Docker).
4. **Record durations and choose the default M.** Record `tests/durations.json` from real runs on
   this machine (shard by shard with `RECORD_DURATIONS=1`; the first split may be by size). Choose
   the smallest `DEFAULT_SHARDS` for which every shard's recorded total is under 7 minutes. Then
   run every shard of the default split, each as its own foreground `scripts/test.sh --shard N/M`
   call with a 600000 ms timeout, and list each shard's wall time and last line in your report.
5. **Docs.** README "Development": a short "Running the whole suite locally" part with the shard
   commands, what shard 1 does extra, how to re-record durations, and that CI runs unsharded.
   `CLAUDE.md` rule 14: change only the last sentence so it names the default, e.g. "a full local
   run is `scripts/test.sh --shard 1/M` then `2/M` … `M/M` (M = `DEFAULT_SHARDS`, now N), each in its
   own foreground call under 10 minutes". Keep the rest of rule 14 as written.

## Out of scope
- Any change to CI, `pyproject.toml` dependencies, or pytest-xdist.
- Marking, skipping, narrowing or speeding up existing tests. Do not edit any existing test.
- Running shards in parallel.

## Done when
- [ ] `scripts/test.sh` with no arguments and with plain pytest arguments behaves as before
      (checked by reading the diff; the tester may run a narrowed call).
- [ ] `scripts/test.sh --shard 1/M` runs lint, format, migrations, its files and the Worker tests;
      shards 2..M run only their files after a migration-head check (tests or the report's runs).
- [ ] Bad `--shard` input exits 2 before Docker is touched (`tests/test_shards.py`).
- [ ] The shards together run every collected test file exactly once, for M = 1..8 and the
      default (`tests/test_shards.py`, union test).
- [ ] `assign` and `load_weights` behave as specified (`tests/test_shards.py`).
- [ ] `tests/durations.json` is recorded from real runs; every shard of the default split was run
      in its own foreground call and finished in under 10 minutes; each wall time and last line is
      in the report.
- [ ] README "Development" and CLAUDE.md rule 14 say how to run a full local check.
- [ ] No new dependency (`pyproject.toml` and `uv.lock` unchanged).
- [ ] Every shard of the default split ends with `== all checks passed` (quote each last line).

## After merge (Peter)
none

## Paid calls
none

## Invariants
- EI-3: the shards run under the same `scripts/test.sh` environment (no provider keys, fake
  providers, `CI=1`); keep the `unset` and `export CI=1` lines ahead of everything.
