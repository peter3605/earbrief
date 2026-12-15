# EAR-68 implementation report

Status: DONE
Summary: `run_pipeline` now fetches the traffic and weather segment only when `config.local` is set and
`gets_local_segment(conn, listener_id)` is true: the primary always (no database read), anyone else only
with a `(listener_id, 'dc_traffic_weather')` row in `listener_topics`. A listener who does not get it has no
fetch, no `"local"` in `stages_run`, `result.local` None and `local=None` to the script.

Files changed:
- src/earbrief/worker/pipeline.py (changed): `gets_local_segment` and the gate in `run_pipeline`. It lives here, not in `local.py`, because `local.py` importing `topics` is a circular import (`topics` -> `cluster` -> `script` -> `local`).
- src/earbrief/topics.py (changed): `LOCAL_TOPIC = "dc_traffic_weather"`, reused in `DC_KEYS`.
- tests/test_local_segment_listeners.py (new): all done-when tests.
- README.md (changed): `LOCAL_SEGMENT` row says who gets the segment.
- docs/specs/public-site.md (changed): the segment's line says who gets it (the brief names this file).

Done when:
- Primary gets it with no `listener_topics` rows, passed to the script: `test_the_primary_alone_gets_it_with_no_listener_topics_at_all`, `test_the_primary_gets_it_without_a_database_read`.
- Opted-in second listener gets it; one with other topics or `dc_local` alone does not, and makes no source fetch (morning multi-listener path): `test_the_primary_gets_it_with_no_topic_rows_and_an_opted_in_listener_too` (counts requests), `test_another_listener_needs_the_topic`.
- First-episode job without opt-in has no segment and no fetch: `test_a_first_episode_job_without_the_topic_has_no_segment` (control: `test_a_first_episode_job_with_the_topic_fetches_the_sources`).
- `LOCAL_SEGMENT=off`: nobody: `test_with_the_segment_off_nobody_gets_it` (primary and an opted-in listener).
- README and public-site spec: updated.
- Full local run: shard 1/5 `== all checks passed`; 2/5 `486 passed ... == all checks passed`; 3/5 `410 passed ... == all checks passed`; 4/5 `799 passed ... == all checks passed`; 5/5 `411 passed ... == all checks passed`.

Tests: scripts/test.sh --shard 1..5/5, 2106 passed in the pytest shards (shard 1 also lint, format, migrations, Worker tests), 0 skipped, 0 failed
Last line of every run: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: `gets_local_segment` is in `worker/pipeline.py`, not `local.py` (circular import, see above). The new test file deletes all `listener_topics` and `topics` rows in teardown, since the `committed` fixture's listener wipe would otherwise fail on them; the catalog is empty outside tests. `docs/specs/public-site.md` was edited because the brief requires it.
Questions for the orchestrator: none
