# EAR-69 test report

Status: PASS
Suite: scripts/test.sh --shard 1..5/5, 2390 passed, 0 skipped, 0 failed (27 script_regression deselected by the default -m)

Default split, each its own foreground call (600000 ms timeout), split includes my new test file:
- 1/5: 326 s wall, 17 files, 309 passed + ruff, format, alembic, Worker; last line `== all checks passed`
- 2/5: 336 s wall, 17 files, 480 passed; last line `== all checks passed`
- 3/5: 438 s wall, 17 files, 380 passed; last line `== all checks passed`
- 4/5: 414 s wall, 19 files, 598 passed; last line `== all checks passed`
- 5/5: 378 s wall, 19 files, 623 passed; last line `== all checks passed`

Done when:
- no-arg / plain pytest args unchanged: diff read (same four commands, same Worker rule); proven by test_unsharded_paths_unchanged (step order against stub tools)
- shard 1 runs lint, format, migrations, files, Worker; 2..M only files after head check: test_shard_1_runs_lint_format_migrations_files_and_worker, test_shard_2_at_head_runs_only_its_files, plus the runs above
- "run shard 1 first" stop: proven by test_shard_2_stops_when_database_is_behind_head and test_shard_2_stops_when_database_has_no_revision (exit 2, exact message, no pytest/ruff ran)
- bad --shard exits 2 before Docker: test_cli_rejects_bad_spec, test_test_sh_bad_shard_exits_2_before_docker; strengthened by test_bad_shard_never_calls_docker_or_uv (stub log stays empty)
- union exactly once, M=1..8 and default: test_shards_cover_every_collected_file_exactly_once (collects with -m '')
- assign / load_weights: test_assign_* (determinism, balance, ties, m > files, m=0), test_load_weights_* (missing, unreadable, median s/byte)
- durations recorded from real runs, every default shard under 10 min: impl report's runs, and my five runs above
- README "Development" and CLAUDE.md rule 14: read; rule 14 only its last sentence changed, names M=5
- no new dependency: `git diff HEAD --quiet -- pyproject.toml uv.lock` clean
- every default shard ends `== all checks passed`: quoted above

Tests added:
- tests/test_shards_script.py: runs scripts/test.sh with stub docker/uv/node/ffmpeg/ffprobe on PATH (no Docker, no database touched); the stub uv answers `alembic heads`/`current` from env, so the head-check stop is proven without moving the shared loop database off head. Covers step order for shard 1, shard 2 with -x passthrough, empty shard, bad specs never calling docker/uv, and the unsharded no-arg and pytest-arg paths.

Failures: none

Beyond the brief:
- Low: the `--shard` parsing block sits above the `unset ... / export CI=1` lines, while the brief (EI-3 note) says keep those ahead of everything. Only `python3 scripts/shards.py` runs there and it reads no env, so no effect today.
- Low: `--shard 01/5` (or `+1/5`) parses as shard 1 in shards.py, but test.sh compares the string to `1`, so it runs shard 1's files without ruff, alembic upgrade or the Worker, and does the head check instead.
- Low: if `alembic current` itself fails, `set -e` with pipefail exits with alembic's code and no "run shard 1 first" message (not reachable once the db steps above succeed).

Notes: shard 3 took 7:16 against the 7-minute target (predicted 373 s for each shard), still under 10 min; the margin is thinner than the recorded weights suggest. Adding a test file reshuffles the greedy split a lot (shard 1 went from 7 to 17 files) but union stays exact. I also ran tests/test_shards_script.py once directly with `uv run pytest` before the shard runs (no database); the shard runs are the checks of record. tests/durations.json was not modified by my runs.

## Round 2

Status: PASS
Suite: scripts/test.sh --shard 1..5/5, 2396 passed, 0 skipped, 0 failed (27 script_regression deselected by the default -m); 89 files = 7+18+17+28+19

Review fixes:
- Blocker (EI-3 order): the `--shard` block now sits after `unset ...` / `export CI=1`. Proven by new test_shard_parsing_runs_after_env_scrub: a stub python3 records the env shards.py starts with; with LLM_API_KEY/TTS_API_KEY set and CI unset, it must see `CI=1` and no keys (the old order would fail it).
- Should fix (non-canonical N): `parse` uses `re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*")`. Proven by test_cli_rejects_bad_spec (`01/5`, `+1/5`, ` 1/5`, `1_0/20` exit 2) and test_bad_shard_never_calls_docker_or_uv (`01/5`, no docker/uv call). New test_out_of_range_spec_keeps_its_message checks `9/4` still says "out of range".
- Note (`alembic current` stderr): `2>/dev/null` dropped, as the impl report says.

Default split, each its own foreground call (600000 ms timeout), with the new tests in place:
- 1/5: 454 s wall, 7 files, 146 passed + ruff, format, alembic, Worker; last line `== all checks passed`
- 2/5: 456 s wall, 18 files, 475 passed; last line `== all checks passed`
- 3/5: 443 s wall, 17 files, 373 passed; last line `== all checks passed`
- 4/5: 364 s wall, 28 files, 761 passed; last line `== all checks passed`
- 5/5: 408 s wall, 19 files, 641 passed; last line `== all checks passed`

Tests added:
- tests/test_shards_script.py: test_shard_parsing_runs_after_env_scrub, test_out_of_range_spec_keeps_its_message

Failures: none
Beyond the brief: none new.
Notes: shards 1-3 took 7:23-7:36, over the 7-minute target the default M was chosen against but well under the 10-minute limit; the split went back to 7 files in shard 1. The tests/test_shards_script.py weight still comes from its size (no recording), so re-record when any shard nears 9 minutes. I did not set RECORD_DURATIONS, so tests/durations.json was not changed by these runs.
