# EAR-B28a test report

Status: FAIL (suite item only; Round 2 full run also hit the 600000 ms cap; every other done-when item is proven)
Suite: full `scripts/test.sh` (no arguments, governor granted, foreground, 600000 ms): ruff, format and alembic passed; pytest reached 47% (about 1,093 of 2,273 tests) with no failure, then hit the cap and I stopped it. There is no final line to quote. Load average 5.12 at the start, 4.13 at the stop. Running when it stopped: `tests/test_jobs.py`, around `test_a_job_builds_the_first_episode_from_the_days_stories` / `test_a_job_uses_the_latest_built_date_not_todays` (existing, unmodified tests that build episodes). Narrowed run `scripts/test.sh tests/test_listen_events.py tests/test_listen_events_probes.py tests/test_account_deletion.py tests/test_api.py -q`: 110 passed, 0 skipped, 0 failed, last line `== all checks passed`.

Done when:
- Migration over rows, constraints, downgrade: proven by test_migration_0031_creates_the_table_over_rows_and_downgrades, plus test_the_table_matches_the_spec_and_holds_no_device_data (columns, types, FK types match the referenced ids, all three FKs ON DELETE CASCADE, both indexes) and test_the_downgrade_with_rows_present_then_the_upgrade (probes)
- ingest: segment_id for stories, null otherwise, received_at = now: test_valid_events_are_stored_with_segment_ids_for_stories_only
- ingest rejects another's, unpublished and missing episodes with no row (EI-4): test_another_listeners_unpublished_and_missing_episodes_are_refused_alike
- chapter out of range: test_a_chapter_out_of_range_is_refused; occurred_at edges both ways: test_occurred_at_edges, and through the route's clock in test_the_route_uses_its_clock_for_the_edges_and_received_at (probe)
- duplicates in a batch and across calls: test_repeats_in_a_batch_and_across_calls_are_duplicates; same id from two listeners: test_the_same_id_from_two_listeners_is_accepted_for_both
- counts add up: every ingest test compares the full IngestResult; test_the_counts_always_add_up checks the sum on its own
- Route 200/422/404/429: test_the_route_replies_with_the_counts, test_malformed_bodies_are_422_and_store_nothing (unknown kind, missing field, naive time, true, floats, negatives, empty, 101), test_no_bearer_a_bad_one_or_no_listener_is_404, test_the_61st_batch_in_an_hour_is_429_and_ingests_nothing
- Account deletion and the sweep: test_deleting_an_account_removes_its_events_and_keeps_another_listeners; test_every_row_keyed_by_the_listener_or_user_is_deleted (populate adds an app_listen_events row)
- Logs (EI-8): test_one_log_line_with_counts_and_the_listener_only; plus test_refused_and_malformed_batches_log_nothing_of_their_events (422, 404, rejected paths; probe)
- openapi.json: test_the_committed_schema_equals_the_served_one and the three path-set tests; test_the_committed_schema_describes_the_body_and_the_reply (probe) checks the request body, the 200 reply, min/max items and the required fields
- README: JSON API section has the paragraph (checked by reading it)
- `scripts/test.sh` ends `== all checks passed`: NOT PROVEN, the full run timed out under load (see Suite)

Tests added:
- tests/test_listen_events_probes.py: table catalog (columns, types, nullability, FK cascades and types, indexes, no device columns); downgrade with rows then upgrade; committed schema body and reply; route edges and received_at from the route's clock; no event contents in logs for 422/404/rejected batches; EI-11 static check that only listen_events.py and account.py name the table

Failures: none in any test that ran

Beyond the brief:
- `ingest` called directly with a negative `chapter_index` would index `views[-1]` and then raise on the CHECK constraint, ending the transaction. The route blocks it with 422, so it is unreachable today. Low.
- `episode_id` maximum appears in openapi.json as the float `9.223372036854776e+18` (from `le=2**63-1`). Harmless for the server; a client code generator could mis-read it. Low.
Notes: The full suite is slow under this load (about 1 test a minute past 47% in the impl's runs; mine reached 47% at 600 s). It needs a longer cap or a quieter machine for a final full run.

## Round 2 (full run)

Status: FAIL (unchanged: the full run hit the cap again; no test failed)
- Governor granted (`scripts/test.sh` not governed). One run: `scripts/test.sh`, no arguments, foreground, 600000 ms timeout.
- ruff check, ruff format (347 files) and alembic passed. pytest reached 44%: 1,019 of 2,273 tests done, all passing (no F, E or s), when the 600 s cap hit. No final line to quote.
- Running at the stop: `tests/test_guards.py::test_another_days_spend_does_not_count` (test 1,020 by collection order; test_grounding.py's 207 had just finished). Existing, unmodified test.
- Load average: 4.27 / 4.26 / 4.43 at the start, 4.51 / 4.74 / 4.76 at the stop (6.46 just after).
- I stopped the run (bash task, `uv run pytest`, pytest pid 48916); no test process is left.
- Done-when items other than the suite stay proven as in Round 1; I did not redo them.
- The suite needs well over 600 s on this machine at load ~4.5. A full green run needs a quieter machine or a longer cap (Peter's call).

