# EAR-B39 implementation report

Status: DONE (narrowed suite passes; `test_fallback.py` has a hang outside it, see Questions)
Summary: The morning run and tick build the primary, then the longest wait, then the date-keyed
rotation (`listeners.build_order`). A refused concurrent connect is tried once more.

Files changed:
- src/earbrief/listeners.py (changed): `build_order`
- src/earbrief/run.py (changed): ordering with id-order fallback, `_connect` retry
- tests/test_build_order.py, tests/test_build_order_run.py (new): 17 tests
- tests/test_run_concurrency.py, tests/test_delivery_tick_probes.py (changed): start dates, see below
- tests/test_run_crash.py (changed): removed unused `tick_db`, `TICK_DAY`
- README.md (changed): "Who builds first", the retry, the tick paragraph

Done when:
- primary, wait, rotation, never published, skipped/failed: test_build_order.py
- same date same order, differs between dates: test_ties_rotate_by_date_and_do_not_depend_on_who_else_runs
- rerun: test_a_rerun_keeps_the_order_builds_nobody_twice_and_charges_nothing_again
- cap over two days: test_a_cap_that_fits_only_some_gives_everyone_an_episode_within_two_days
- tick, own local date: test_the_tick_orders_by_each_listeners_own_local_date
- ordering fails: test_a_failed_ordering_leaves_every_episode_built_in_id_order
- connect refused once / twice: test_a_refused_connection_is_tried_once_more
- With ordering temporarily replaced by id order, the cap, tick and run-order tests failed.

Tests: scripts/test.sh in groups, 342 passed, 0 skipped, 0 failed, 1 deselected (below).
Last line of the final run: `== all checks passed` (test_fallback.py with the hanging test deselected)
Migrations: none
Paid calls: none
Tests whose expected result changed: none. Setup only: `add_listeners` now starts guests a day
apart in id order, and `test_flag_off_worker_builds_every_zone_...` does the same, so their id-order
assertions hold under the new rule instead of depending on a hash tie.
Deviations from the brief: the order is worked out after the primary's run, so it cannot cost their
episode even on a lost connection; the query has lock (5 s) and statement (30 s) timeouts. A group
of three test files overran 10 minutes and was stopped, as was the next run of test_fallback.py.
Questions for the orchestrator: `tests/test_fallback.py::test_every_provider_down_publishes_nothing_and_pushes_an_alert`
hangs forever. The stack shows `run_one` -> `spend_so_far` (run.py) reading `daily_spend` on the
run's own connection, which waits on the test transaction's TRUNCATE lock. That call came with
EAR-B38 (58e4efb; absent in its parent), so it should hang there and in CI too (inferred, not run at
HEAD). It is outside this brief, so I left it. Who fixes it? (Likely the test: stub the read there.)

## Fix round 1
Status: DONE (changes 1-4)

1. `run.py` `in_build_order`: any ordering failure, a lost connection included, now calls
   `_require_database(conn)` and uses id order. The unused `DBAPIError` import is gone.
2. Docstrings in `run.py` and `tests/test_run_concurrency.py` describe the build order.
3. `tests/durations.json`: added build_order 0.5, build_order_more 139.5, build_order_run 234.5,
   run_crash 124.7, run_crash_more 138.1. No other entry changed.
4. `DEFAULT_SHARDS = 12` in `scripts/shards.py`; the README shard commands and default say 12.

Tests replaced, as the brief says: `test_a_lost_connection_while_ordering_ends_the_run_after_the_primary`
by `test_a_lost_connection_while_ordering_still_builds_everyone_in_id_order` (concurrency 1 and 2)
and `test_a_database_unreachable_while_ordering_ends_the_run_after_the_primary`.

Tests: build_order + build_order_run 19 passed; build_order_more + run_concurrency 40 passed;
run_crash + run_crash_more 26 passed; then, after change 4, test_shards + test_shards_script 44
passed. Last line of the final run: `== all checks passed`. The full suite was not run.
Migrations: none. Paid calls: none.

For the orchestrator: `CLAUDE.md` rule 14 still says M is 9 (not edited, as the brief says).
