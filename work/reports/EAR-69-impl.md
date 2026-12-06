# EAR-69 implementation report

Status: DONE
Summary: `scripts/shards.py` (assign, load_weights, CLI), `scripts/test.sh --shard N/M`, a duration
recording hook in `tests/conftest.py`, `tests/durations.json` recorded from real runs, and
`tests/test_shards.py`. DEFAULT_SHARDS = 5 (4 gave 466 s shards, over 7 min; 5 gives about 373 s).

Files changed:
- scripts/shards.py (new): stdlib split logic and `N/M` CLI (exit 2 on bad input)
- scripts/test.sh (changed): `--shard N/M`; the no-arg and plain-pytest paths are the same commands as before
- tests/conftest.py (changed): hook inert unless EARBRIEF_DURATIONS_OUT is set; merges per-file seconds
- tests/durations.json (new): 88 files, recorded from real runs (size-balanced 8-way pass, then merged)
- tests/test_shards.py (new): union test M=1..8 and default (collects with `-m ''`), assign, load_weights, CLI, test.sh bad input
- README.md (changed): "Running the whole suite locally" under Development
- CLAUDE.md (changed): rule 14 last sentence only

Done when:
- no-arg / pytest-arg behaviour unchanged: those paths in test.sh run the same four steps (diff)
- shard 1 full checks; shards 2..M head check then pytest: the runs below; head check by reading (not run failing)
- bad `--shard` exits 2 before Docker: test_cli_rejects_bad_spec, test_test_sh_bad_shard_exits_2_before_docker
- union exactly once, M=1..8 and default: test_shards_cover_every_collected_file_exactly_once
- assign / load_weights: test_assign_*, test_load_weights_*
- durations recorded, every default shard run in its own foreground call (below)
- docs: README and CLAUDE.md rule 14
- no new dependency: pyproject.toml and uv.lock unchanged

Default split runs (`scripts/test.sh --shard N/5`, last line of each: `== all checks passed`):
- 1/5: 6:50 wall (incl. ruff, alembic, Worker tests)
- 2/5: 6:19 wall (634 passed, 27 deselected)
- 3/5: 6:27 wall
- 4/5: 5:22 wall
- 5/5: 4:54 wall
Recording pass (8-way size split): 1/8 8:00, 2/8 2:03, 3/8 1:27, 4/8 3:57, 5/8 8:41, 6/8 2:59, 7/8 3:14, 8/8 1:08, all `== all checks passed`.
Final narrowed run: `scripts/test.sh tests/test_shards.py`: 25 passed; last line `== all checks passed`.

Tests: scripts/test.sh, 25 passed in the narrowed run, 0 skipped, 0 failed; every shard of 1..5/5 passed
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: during recording I moved tests/durations.json aside between shards (so the split stayed the size-based one); this is not in the committed code. Shard 1 at 6:50 is close to the 7-minute target because of lint and Worker tests, still well under 10.
Questions for the orchestrator: none

## Fix round 1

Status: DONE
- Blocker: moved the `--shard` parsing block in scripts/test.sh to after `export CI=1` (still before the tool check and Docker, so a bad spec still exits 2 first).
- Should fix: `parse` in scripts/shards.py now requires `re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*", spec)`, else the "expected N/M with integers" ValueError; the range check is unchanged. Added `01/5`, `+1/5`, ` 1/5`, `1_0/20` to `test_cli_rejects_bad_spec` (tests/test_shards.py) and `01/5` to `test_bad_shard_never_calls_docker_or_uv` (tests/test_shards_script.py).
- Optional: dropped `2>/dev/null` on `alembic current`.
- Tests whose expected result changed: none (cases added only).
- Tests: `scripts/test.sh tests/test_shards.py tests/test_shards_script.py`, 37 passed. Last line: `== all checks passed`
