# EAR-69b: Give every test shard 2x headroom under the 10-minute cap

Story: none (orchestrator follow-up to EAR-69, 2026-12-06; Peter to groom it, see work/BLOCKED.md)
Depends on: EAR-69

## Goal
A full local run (`scripts/test.sh --shard N/M`, N = 1..M) finishes every shard inside the
10-minute foreground cap, even when the machine is loaded. Right now it often doesn't.

## Context to read
- `docs/decisions/0021-test-shards.md`, including `## Changes` (2026-12-06): the contract.
- `scripts/shards.py`, `tests/test_shards.py`, `tests/test_shards_script.py`, `tests/durations.json`.
- `work/reports/EAR-B29b-test.md` line 6: per-shard wall times of the 8-way split under load.
- `README.md` "Running the whole suite locally"; `CLAUDE.md` rule 14 (last sentence only).

## What to build
1. **Split the two heavy files.** Move whole test functions and classes, unchanged, from
   `tests/test_jobs.py` into a second file `tests/test_jobs_more.py`, and from
   `tests/test_delivery_tick_probes.py` into `tests/test_delivery_tick_probes_more.py`. Aim for
   roughly equal recorded time in each half. Module-level helpers, classes and fixtures that both
   halves need move to `tests/jobs_support.py` and `tests/delivery_probes_support.py`. Those are
   modules, not test files, and both halves import from them. No test body, assertion, parametrisation
   or fixture scope changes. If a module- or session-scoped fixture would behave differently when
   split, keep those tests together and say so.
   - **Proof that nothing was lost:** before and after, collect with `-m ''` and compare the multiset
     of test node names (function or class::method plus parameter id, without the file path). They
     must be identical, and the counts equal. Put the commands and counts in your report.
2. **`scripts/shards.py`:**
   - `SHARD1_EXTRA_S`: seconds for shard 1's extra steps (ruff, the format check, alembic upgrade,
     the Worker tests), measured on this machine and rounded up to the next 10 s.
   - `assign(files, weights, m, *, head_start=0.0)`: shard 1 starts at `head_start`. Existing calls
     behave as before.
   - The CLI and `shard_files` pass `SHARD1_EXTRA_S`.
   - `DEFAULT_SHARDS`: the smallest M for which every shard's recorded total (shard 1 including
     `SHARD1_EXTRA_S`) is at most 300 s.
3. **`tests/durations.json`:** re-record from real runs, so the new files have entries. The old
   entries for the two split files are replaced.
4. **`tests/test_shards.py`, new tests only:**
   - `head_start` gives shard 1 less work, on a known example;
   - every file in `tests/durations.json` is at most 240 s;
   - with the default split and the recorded weights, every shard's total is at most 300 s.
   Existing tests stay as they are.
5. **Docs:** in the README section, the new default and the 300 s/240 s rules; in `CLAUDE.md` rule 14,
   only the "(…, now 5)" number.

## Out of scope
- CI, dependencies, pytest-xdist, and running shards in parallel.
- Changing, skipping, marking or speeding up any test. Moving tests between files is the only change
  to existing tests.

## Done when
- [ ] The collected test node names (without file paths) are identical before and after, and the
      counts are equal (report, with commands).
- [ ] `assign` with `head_start`, the 240 s file limit and the 300 s default-split limit are covered by
      tests in `tests/test_shards.py`, and the union test still passes for M = 1..8 and the default.
- [ ] `tests/durations.json` is re-recorded, with entries for the new files.
- [ ] Every shard of the new default split was run in its own foreground call, one at a time. Each
      ended `== all checks passed` in under 10 minutes; quote each last line and wall time.
- [ ] README and the CLAUDE.md rule 14 number are updated.
- [ ] `pyproject.toml` and `uv.lock` are unchanged.

## After merge (Peter)
none

## Paid calls
none

## Invariants
- EI-3: shards run under `scripts/test.sh`'s scrubbed environment, which is unchanged.

## Changes
- 2026-12-06, answer to the implementer's BLOCKED question: wall times ran about 2x the recorded
  durations at load average ~10, so 300 s recorded is not enough headroom.
  1. Record the two unrecorded files (`tests/test_local_segment_listeners.py`,
     `tests/test_shards_script.py`) with a narrowed `RECORD_DURATIONS=1 scripts/test.sh <those two
     files>` run. Keep the other entries as they are.
  2. Lower the per-shard target to **240 s recorded** (shard 1 including `SHARD1_EXTRA_S`), and set
     `DEFAULT_SHARDS` to the smallest M that meets it. The 300 s test becomes 240 s; the
     file limit stays 240 s.
  3. Run every shard of the new default, one at a time, each its own foreground call. If one hits
     the cap, record its wall time and go on to the next; do not re-run it.
  No background runs at all (rule 13): run every `scripts/test.sh` in the foreground and let it return.
- 2026-12-06, fix round 1 (after `work/reports/EAR-69b-test.md`, FAIL): the tester's shards 1-4 hit
  the cap at load average ~170 from other sessions, and shard 5 then failed with 219 errors. The
  errors are a ForeignKeyViolation on `listener_topics_listener_id_fkey` in the conftest `conn`
  fixture's `DELETE FROM listeners WHERE id <> 1`, from rows the stopped shards left behind.
  1. Make the `conn` fixture's cleanup delete every row that references a non-primary listener
     (at least `listener_topics`, and any other table with an FK to `listeners` that lacks
     `ON DELETE CASCADE`) before deleting the listeners, so a stopped run cannot break the next one.
     Add a test that leaves such rows behind and shows the cleanup still works.
  2. Then run `FRESH_DB=1 scripts/test.sh --shard 1/9` and shards 2/9 ... 9/9, each its own
     foreground call, under the rules in the change above. Quote every last line and wall time,
     and the load average (`uptime`) before each shard.
  3. If the build governor refuses a run, stop and report it (CLAUDE.md rule 11). Do not wait.
