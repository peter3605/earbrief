# EAR-B28a implementation report

Status: BLOCKED (code complete; the full suite will not finish inside the 600000 ms foreground cap)
Summary: Migration 0031 and `app_listen_events`, `src/earbrief/listen_events.py` (`ingest`), and
`POST /api/v1/listen-events` (strict ints, aware datetimes, 1 to 100 events, 60 batches an hour, 429
returned). Account deletion removes the rows. Schema regenerated, README updated.

Files changed:
- migrations/versions/0031_app_listen_events.py (new): table, constraints, index; downgrade drops it
- src/earbrief/listen_events.py (new): `EventIn`, `IngestResult`, `ingest`, constants
- src/earbrief/web/api.py (changed): route, models, `LISTEN_EVENTS_LIMIT = 60`
- src/earbrief/account.py (changed): explicit `DELETE FROM app_listen_events` in `_delete_rows`
- docs/api/openapi.json (changed): regenerated with `python -m earbrief.web.api --write-schema`
- README.md (changed): JSON API section, listening events paragraph
- tests/test_listen_events.py (new): migration, ingest, route, deletion, log (caplog) tests
- tests/test_api.py, test_api_listener.py, test_api_onboarding.py (changed): `B28A_PATHS` in the
  schema path-set checks
- tests/test_account_deletion.py (changed): `app_listen_events` added to the swept table set and
  to `populate`

Done when:
- Migration over rows, constraints, downgrade: test_migration_0031_creates_the_table_over_rows_and_downgrades
- ingest rules, edges, duplicates, two listeners, counts: the `test_*` ingest tests in tests/test_listen_events.py
- Route 200/422/404/429: test_the_route_replies_with_the_counts, test_malformed_bodies_are_422_and_store_nothing,
  test_no_bearer_a_bad_one_or_no_listener_is_404, test_the_61st_batch_in_an_hour_is_429_and_ingests_nothing
- Deletion and the sweep: test_deleting_an_account_removes_its_events_and_keeps_another_listeners;
  test_every_row_keyed_by_the_listener_or_user_is_deleted
- Logs (EI-8): test_one_log_line_with_counts_and_the_listener_only
- openapi.json: test_the_committed_schema_equals_the_served_one (in the narrowed run)
- README: done
- `== all checks passed` on a full run: NOT MET (see below)

Tests: narrowed run `scripts/test.sh tests/test_listen_events.py tests/test_api.py
tests/test_api_listener.py tests/test_api_onboarding.py tests/test_api_probes.py
tests/test_account_deletion.py tests/test_account_deletion_probes.py -q`: last line
`== all checks passed`. Full `scripts/test.sh`: started three times (the first piped through `tail`,
my mistake); each passed ruff, format and alembic and showed no failure up to about 47% of pytest,
then crawled (ffmpeg-heavy tests, load average about 5) and hit the 600000 ms cap. I stopped each
run; there is no full-run last line to quote.
Migrations: 0031: adds `app_listen_events`; downgrade drops it (tested).
Paid calls: none
Tests whose expected result changed: test_account_deletion `test_every_row_keyed_by_the_listener_or_user_is_deleted`
(the table set gains `app_listen_events`); the three schema path-set tests gain `B28A_PATHS`.
Deviations from the brief: bounds beyond the spec (`episode_id` <= 2^63-1, `chapter` <= 32767,
`position_ms` <= 2^31-1, `occurred_at` must be a string) so an oversized value is 422 and not a
database error. A repeat of a rejected event counts as rejected, not duplicate.
Questions for the orchestrator: The full suite needs more than 600000 ms on this machine right now.
May the orchestrator (or a run with a longer limit) do the final full run? Nothing in the narrowed
run or the first 47% of the full run failed.

## Fix round 1 (extra full run)

Status stays BLOCKED. Governor granted. One verbose run (`-v`, a slip, so it skipped the Worker
step) reached 25% in 180 s and was in `tests/test_delivery_tick.py`. The no-argument run then ran
the foreground cap out again: 25% in 180 s, then about 1 test a minute. At the stop, the running
tests were the existing, unmodified `tests/test_delivery_tick.py` ones
(`test_shared_stages_run_for_the_primary_are_reused_and_run_again_after_the_refresh`, then
`test_a_tick_without_the_primar...`), each shelling out to ffmpeg at about 100% CPU with load
average about 4. Nothing in the new code runs there (no `listen_events`, no route), and segment
ids were advancing, so this reads as load, not a hang. Earlier runs stalled at 47%, which I did
not identify. No full-run last line to quote.
