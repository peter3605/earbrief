# EAR-68 test report

Status: PASS
Suite: scripts/test.sh --shard 1/5 .. 5/5, 2252 passed in shards 2-5 (634 + 639 + 574 + 405; shard 1's pytest count not captured), 0 skipped, 0 failed
Last lines: 1/5 `== all checks passed`; 2/5 `634 passed, 2 warnings in 320.98s` / `== all checks passed`; 3/5 `639 passed, 2 warnings in 517.32s` / `== all checks passed`; 4/5 `574 passed, 2 warnings in 370.69s` / `== all checks passed`; 5/5 `405 passed, 27 deselected, 3 warnings in 360.33s` / `== all checks passed`

Done when:
- Primary fetches and scripts the segment with no listener_topics rows: proven by `test_the_primary_alone_gets_it_with_no_listener_topics_at_all` (a "local" segment written for listener 1, one set of source requests) and `test_the_primary_gets_it_without_a_database_read` (a connection that raises on execute)
- Opted-in second listener gets it; other topics and `dc_local` alone do not, with no traffic or weather fetch, in the morning multi-listener path: proven by `test_the_primary_gets_it_with_no_topic_rows_and_an_opted_in_listener_too` (exactly 2 x the sources fetched across 4 listeners) and `test_another_listener_needs_the_topic`
- First-episode job without the opt-in has no segment: proven by `test_a_first_episode_job_without_the_topic_has_no_segment` (no source request, no "local" segment), with the control `test_a_first_episode_job_with_the_topic_fetches_the_sources`
- `LOCAL_SEGMENT=off`: nobody gets it: proven by `test_with_the_segment_off_nobody_gets_it` (primary and an opted-in listener; no requests, no segment, both episodes still written)
- README `LOCAL_SEGMENT` row and `docs/specs/public-site.md` updated: checked by reading the diff; both say off means nobody, on means the primary always and others only with `dc_traffic_weather`
- Full local run, five shards in turn: all five end `== all checks passed` (above)

Tests added:
- tests/test_local_segment_listeners.py: `test_a_guest_without_the_topic_runs_exactly_as_with_the_segment_off` and `test_an_opted_in_guest_gets_the_stage_and_passes_it_to_the_script` call `run_pipeline` directly for a non-primary listener and check what the brief's "What to build" lists but the implementer's tests did not reach: no "local" in `stages_run`, `result.local` None, the script called with `local=None`, and no source request (and the opposite for an opted-in guest). Ruff fixed the import order; nothing else changed in that file.

Failures: none

Beyond the brief: none found. The decision reads only the listener's own `listener_topics` row (EI-4); the primary path never queries (morning-run rule); `config.local is None` is checked first, so off means nobody (EI-11).
Notes: shard 3 took 8m37s, close to the 10-minute limit. The per-shard pytest counts differ from the implementer's report (486/410/799/411 there); the totals for shards 2-5 also differ. Possibly the sharding moved files, which is worth a look but does not affect this task. Shard 5 deselected 27 tests, as `scripts/test.sh` does by design (not checked further).
