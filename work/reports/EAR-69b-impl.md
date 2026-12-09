# EAR-69b implementation report

Status: DONE
Summary: The two heavy files are split (node-name multiset identical, 2440 vs 2440). `scripts/shards.py` has `SHARD1_EXTRA_S`=10 and `assign(head_start=)`. Per the 2026-12-06 answer, the two unrecorded files are now recorded, the target is 240 s recorded, and `DEFAULT_SHARDS` is 9. All 9 shards passed in their own foreground calls, each under 10 minutes.

Files changed:
- tests/test_jobs.py (changed), tests/test_jobs_more.py (new), tests/jobs_support.py (new): jobs split 25/26 tests, shared helpers in support
- tests/test_delivery_tick_probes.py (changed), tests/test_delivery_tick_probes_more.py (new), tests/delivery_probes_support.py (new): same split
- tests/test_delivery_tick.py, test_account_deletion.py, test_account_deletion_probes.py, test_local_segment_listeners.py (changed): import helpers from jobs_support instead of test_jobs
- scripts/shards.py (changed): SHARD1_EXTRA_S=10.0, assign(head_start=), DEFAULT_SHARDS=9
- tests/test_shards.py (changed): 3 new tests (head_start, 240 s file cap, 240 s default-split cap)
- tests/durations.json (changed): split-file entries replaced; test_local_segment_listeners 180.9 s and test_shards_script 5.9 s recorded
- README.md, CLAUDE.md (changed): shard commands and rule 14 say 9, 240 s

Proof nothing was lost: `pytest --collect-only -q -m ''` before and after, file paths stripped, random tokens masked, sorted: 2440 vs 2440, diff empty (excluding the 3 new shard tests).

Recorded totals at M=9 (shard 1 includes 10 s): every shard 229 s. M=8 gives 258 s, which is over 240, so 9 is the smallest.

Shard runs (each its own foreground `scripts/test.sh --shard N/9`; wall time includes setup; last line of every run: `== all checks passed`):
- 1/9: 355 s, `== all checks passed`
- 2/9: 467 s, `== all checks passed`
- 3/9: 507 s, `== all checks passed`
- 4/9: 328 s, `== all checks passed`
- 5/9: 444 s, `== all checks passed`
- 6/9: 422 s, `== all checks passed`
- 7/9: 298 s, `== all checks passed`
- 8/9: 357 s, `== all checks passed`
- 9/9: 393 s, `== all checks passed`
No shard hit the cap. Load average was 8-11 throughout.

Done when:
- Node names identical: met (commands above).
- Shard tests (head_start, 240 s file cap, 240 s default-split cap): met by the 3 new tests in tests/test_shards.py, run in shards.
- durations.json re-recorded: met for the split files (load-normalised at the earlier round) and the two unrecorded files (raw); other entries kept as they were, per the Changes note.
- Every shard under 10 min, own foreground call: met (above).
- README and CLAUDE.md updated: met.
- pyproject.toml, uv.lock unchanged: met.

Tests: scripts/test.sh --shard 1/9 .. 9/9, 0 failed; last line of 9/9: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief:
- Step 1 recording: a narrowed `scripts/test.sh <files>` does not honour `RECORD_DURATIONS` (only `--shard` runs do), so I ran `EARBRIEF_DURATIONS_OUT=$PWD/tests/durations.json scripts/test.sh tests/test_local_segment_listeners.py tests/test_shards_script.py` (19 passed, 188 s, `== all checks passed`). That is the variable `RECORD_DURATIONS` sets; no script change.
- Split-file durations are load-normalised, not raw (earlier round). SHARD1_EXTRA_S measured about 7 s outside pytest, rounded up to 10.
- Helpers used by only one half stayed in that half; only shared ones are in the support modules.
Questions for the orchestrator: none

## Fix round 1

Status: BLOCKED (fix built and tested; shard evidence not obtainable at current machine load)

Files changed:
- tests/conftest.py (changed): new `clear_other_listeners(connection)`, used by the `conn` fixture. It reads every single-column FK to `listeners` without ON DELETE CASCADE from pg_constraint, deletes rows where that column is <> 1, then deletes the listeners other than 1. Covers `listener_topics`, `jobs` and any table added later.
- tests/test_schema.py (changed): new `test_conn_cleanup_removes_listeners_that_have_referencing_rows` (a listener 2 with a `listener_topics` row; cleanup must remove both; it fails with the old DELETE). Added to an existing file so durations.json and the split are unchanged.

Verification: `scripts/test.sh tests/test_schema.py`: 18 passed, last line `== all checks passed`.

Shard runs (each its own foreground call, `FRESH_DB=1` on the first):
- 1/9: load average 39.8 before. Hit the 600 s cap, not re-run. Stopped.
- 2/9: load average 72.1 before. Hit the 600 s cap, not re-run. Stopped.
- 3/9 to 9/9: not run. Other sessions hold the load average at 40-70 (it was 8-11 in round 1), so each would almost certainly hit the cap and spend 10 minutes for no information.

Done when "every shard ended == all checks passed under 10 min": NOT met in this round. The round 1 runs (load 8-11) all passed.

Tests: scripts/test.sh tests/test_schema.py, 18 passed, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations: stopped after two capped shards instead of running 3/9-9/9 (see above).
Questions for the orchestrator: Re-run the nine shards when the load average is under ~15, or accept round 1's runs plus the cleanup fix? The stopped runs left committed rows behind; the new cleanup handles them, so no FRESH_DB is needed.

## Resume after B34 (2026-12-09)

Status: DONE
- tests/test_jobs.py conflict (UU) resolved: kept 69b's split (the stashed side had removed the moved block; the upstream block 650-1268 was dropped). Marked with `git add tests/test_jobs.py`; nothing committed.
- B34's one new test, `test_a_timeout_still_fails_the_job_at_once_when_the_accounting_fails`, added unchanged to tests/test_jobs_more.py, next to `test_an_unexpected_error_still_fails_the_job_when_the_accounting_fails`, its sibling in the second half.
- Count check against HEAD's tests/test_jobs.py: 52 test functions in HEAD, 52 across test_jobs.py + test_jobs_more.py, 52 unique; none missing, none extra; the AST dump of every test function is identical to HEAD's.
- Other split files: `git diff 590ba47^ HEAD` shows B34 touched none of them (only test_jobs.py among the split files), so no further merge was needed.
- Shard balance: one test of a few seconds added; durations.json (178.2 and 182.8 s) stays under the 240 s cap, so scripts/shards.py and tests/durations.json are unchanged.
- Last line of `scripts/test.sh tests/test_jobs.py tests/test_jobs_more.py tests/test_shards.py` (94 passed): `== all checks passed`

## Fix round 2

Fixed tests/test_schema.py `test_conn_cleanup_removes_listeners_that_have_referencing_rows`: it now inserts its own topic row (`cleanup_probe`, `ON CONFLICT (key) DO NOTHING`, inside the rolled-back `conn`, as tests/test_listener_report.py does) and references that key instead of 'world'. It depends on no migrated or leftover topic. Topic keys cannot contain hyphens (`topics_key_check`), hence the underscore. The cleanup assertions are unchanged.

- `scripts/test.sh --shard 6/9`: 264 passed. Last line: `== all checks passed`
- `scripts/test.sh tests/test_schema.py`: 18 passed. Last line: `== all checks passed`
