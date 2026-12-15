# EAR-69b test report (resume after B34, 2026-12-09)

Status: PASS (fix round 2; earlier FAIL kept below)
Suite: scripts/test.sh --shard N/9, N = 1..9, each its own foreground call: 2486 passed, 0 skipped, 0 failed (27 script_regression deselected by addopts, as in CI)

Shard runs (load average from `uptime` before each; wall time of the whole scripts/test.sh call):
- 1/9: load 2.2, 155 s, 220 passed, `== all checks passed`
- 2/9: load 4.0, 177 s, 112 passed, `== all checks passed`
- 3/9: load 3.3, 182 s, 420 passed, `== all checks passed`
- 4/9: load 2.7, 106 s, 453 passed (27 deselected), `== all checks passed`
- 5/9: load 3.2, 158 s, 276 passed, `== all checks passed`
- 6/9: load 3.4, 155 s, rc=1, last line `1 failed, 263 passed, 2 warnings in 153.53s`
- 7/9: load 2.6, 160 s, 298 passed, `== all checks passed`
- 8/9: load 2.9, 161 s, 229 passed, `== all checks passed`
- 9/9: load 2.1, 161 s, 214 passed, `== all checks passed`
No shard came near the 600 s cap; the slowest was 182 s.

Done when:
- Node names identical before and after: proven in my earlier round (2440 = 2440, split files 59 = 59 and 27 = 27). The implementer's resume note says B34's test went into test_jobs_more.py unchanged (52 = 52 functions against HEAD); test_jobs.py and test_jobs_more.py together ran green in shards.
- head_start, 240 s file limit, 240 s default split, union for M = 1..8 and default: proven by the tests in tests/test_shards.py, all passed in their shard.
- durations.json re-recorded with entries for the new files: met; no entry over 240 s.
- Every shard under 10 minutes and ending `== all checks passed`: NOT MET. All nine finished in under 10 minutes, but shard 6/9 failed (below).
- README and CLAUDE.md rule 14 number (9): met.
- pyproject.toml and uv.lock unchanged: met (empty diff).
- Each test collected once: the nine shards' file lists are 94 files, 94 unique, equal to `shards.test_files()`. Pytest node ids include the file, so no test can run in two shards.

Tests added: none this round (the two from my earlier round in tests/test_shards.py ran and passed in their shard).

Failures:
- test_conn_cleanup_removes_listeners_that_have_referencing_rows in tests/test_schema.py (added in fix round 1): expected the cleanup assertions to run; got `ForeignKeyViolation ... listener_topics_topic_key_fkey` on its own setup INSERT, `INSERT INTO listener_topics (listener_id, topic_key) VALUES (:l, 'world')`. Likely cause: migrations do not seed `topics`, so a `'world'` row exists only if an earlier run left one in the loop database. The implementer's narrowed run passed on such leftover state. Fix (test-only, for the implementer): insert the topic in the same rolled-back `conn` first, e.g. `INSERT INTO topics (key, name, description, position) VALUES ('ear69b_leftover', ..., 0)`, as tests/test_listener_report.py:74 does, and use that key.

Beyond the brief: none new. The earlier one (a stopped shard leaves rows behind) is what fix round 1's `clear_other_listeners` addresses; its code looks right, but its test does not yet prove it (above).
Notes: I did not fix the failing test myself, because it is the implementer's proof for fix round 1 and the fix is theirs to make. The load was 2-4 throughout, so 240 s recorded gave plenty of headroom: wall times were about 0.46 to 0.79 of the recorded 229 s.

## Round 3 (fix round 2)
- Changed since my 9-shard run: only tests/test_schema.py (`git diff` unstaged: 1 file, +7 -1); staged files as before.
- `scripts/test.sh --shard 6/9`: load 4.05, 157 s, 264 passed. Last line: `== all checks passed`. Other eight shards stand. Every Done-when item is now met.
- The test now inserts its own `cleanup_probe` topic in the rolled-back conn (ON CONFLICT DO NOTHING) and relies only on listener 1, which migration 0017 seeds. No leftover row needed.
- Still proves the cleanup: listener_topics.listener_id REFERENCES listeners(id) with no ON DELETE CASCADE (0025), so if clear_other_listeners skipped listener_topics, its `DELETE FROM listeners` would raise ForeignKeyViolation; the listener_topics count assertion would also catch a partial clear.
