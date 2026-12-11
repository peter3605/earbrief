# EAR-69 review report

Verdict: CHANGES
Summary: A clean, small change. `scripts/shards.py` is pure and stdlib-only, the unsharded paths of
`scripts/test.sh` are the same commands as before, the conftest hook is inert unless the env var is set,
and the tester's stub-tool tests pin the step order well. Two small fixes are needed before it lands:
one breaks an instruction the brief gives under Invariants, and one lets a shard print
`== all checks passed` without running lint, format, migrations or the Worker.

Findings:
- [Blocker] scripts/test.sh:20-28: the `--shard` block runs before the `unset ...` / `export CI=1` lines
  (30-32). The brief's Invariants section (EI-3) says to "keep the `unset` and `export CI=1` lines ahead
  of everything". Nothing leaks today, because shards.py reads no env, but this is an unreported
  deviation from an explicit instruction about EI-3, and the next edit to that block would inherit
  the wrong order. Fix: move lines 20-28 unchanged to directly after `export CI=1` and before
  `db_name=`. That still comes before the tool check and Docker, so "exit 2 before Docker" still holds.
  Re-run tests/test_shards_script.py and tests/test_shards.py.
- [Should fix] scripts/shards.py:82-90 with scripts/test.sh:25,70,94: `parse` accepts non-canonical
  integers (`01/5`, `+1/5`, ` 1/5`, and `1_0/20`, which Python reads as 10). test.sh then compares
  the raw string with `1`, so `--shard 01/5` runs shard 1's files with no ruff, format, alembic
  upgrade or Worker tests, and still ends `== all checks passed`. Rule 12 relies on that line. Fix:
  in `parse`, reject anything that does not match `re.fullmatch(r"[1-9][0-9]*/[1-9][0-9]*", spec)`.
  Raise the "expected N/M with integers" ValueError, then keep the existing range check so `9/4`
  still says "out of range". Add `"01/5"`, `"+1/5"`, `" 1/5"` and `"1_0/20"` to
  `test_cli_rejects_bad_spec`, and add `"01/5"` to the spec list in
  `test_bad_shard_never_calls_docker_or_uv`.
- [Note] scripts/test.sh:76: if `alembic current` itself fails, `2>/dev/null` hides why, and
  `set -e`/pipefail exits with alembic's code and no message. This is unlikely, because the
  database was just reached through psql. If you are in the file anyway, drop the `2>/dev/null`.
  Not required.
- [Note] tests/durations.json has no entry for tests/test_shards_script.py, so the split weights it
  by size, as decision 0021 intends. In the tester's runs, shard 3/5 took 7:18 against the
  predicted ~6:13 (373 s). That is still under 10 minutes, but the margin is thinner than
  recorded. Re-record when shards start getting close to 9 minutes.
- [Note] Adding one test file reshuffled the greedy split a lot (shard 1 went from 7 to 17 files).
  This is expected with longest-first greedy, and the union test keeps it correct.

Tester's "beyond the brief" items: the parse-order item is the Blocker above, and `01/5` is the
Should fix above. Fix both in this task: each is a few lines. The `alembic current` item is a Note
and can wait.

Checked and fine: no-arg and plain-pytest paths match the old script line for line; the union test
collects with `-m ''` (said in its docstring) and fails on an empty or partial collection; the stubbed
tests never touch Docker; the hook writes only when EARBRIEF_DURATIONS_OUT is set, and the stub runs
strip it; CLAUDE.md rule 14 changed only in its last sentence; README documents shards, shard 1's
extra steps, re-recording, and that CI runs unsharded; no change to CI, pyproject.toml or uv.lock;
no existing test edited.

Invariants checked: EI-3 holds in effect (no provider path added; env scrubbing still precedes every
uv/pytest call) but the brief's EI-3 ordering instruction is not followed (Blocker); EI-9, EI-10 (no
migration), EI-11 not touched.
For the orchestrator: work/PLAN.md and work/STATE.md also have uncommitted changes. They are
yours, and I did not review them.

## Round 2

Verdict: PASS
Summary: Both round 1 findings are fixed as asked, each with a test that would fail on the old code.
The optional Note was taken too. No other changes beyond the fixes and their tests.

Earlier findings:
- [Blocker] EI-3 ordering: fixed. scripts/test.sh:20-22 (`unset ...`, `export CI=1`) now come before
  the `--shard` block (24-32), which still runs before the tool check and Docker.
  tests/test_shards_script.py:176 test_shard_parsing_runs_after_env_scrub uses a stub python3 to show
  that shards.py starts with `CI=1` and no keys. The fake key values are dummy strings, not secrets.
- [Should fix] non-canonical N/M: fixed. scripts/shards.py:84 applies the fullmatch before the range
  check. `01/5`, `+1/5`, ` 1/5` and `1_0/20` are in test_cli_rejects_bad_spec, `01/5` is in
  test_bad_shard_never_calls_docker_or_uv, and test_out_of_range_spec_keeps_its_message keeps the
  `9/4` message. With this, test.sh's `= 1` string comparison and shards.py's N always agree.
- [Note] `alembic current` stderr: done (scripts/test.sh:76 no longer hides it).
- Both timing Notes still apply.

Findings:
- [Note] In the tester's round 2 runs, shards 1-3 took 7:23-7:36 of wall time. The brief's 7-minute
  target is against recorded totals, not wall time, and every shard is still well under the 10-minute
  limit. Re-record durations (or move to M=6) once any shard nears 9 minutes.

Invariants checked: EI-3 holds, and the brief's ordering instruction is now followed and tested.
EI-9, EI-10 (no migration) and EI-11 are not touched.
For the orchestrator: none. work/PLAN.md and work/STATE.md are yours and were not reviewed.
