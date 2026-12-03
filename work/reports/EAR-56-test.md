# EAR-56 test report

Status: PASS
Suite: scripts/test.sh, 1614 passed, 0 skipped, 0 failed (27 deselected by config). Last line: `== all checks passed`

Done when:
- Unset settings mean today: test_run.py/test_guards.py unchanged and pass; test_unset_settings_run_every_listener_one_after_another_in_id_order (start/end strictly alternate in id order, max in flight 1), test_both_settings_unset_mean_todays_run
- Bad values: test_a_bad_concurrency_means_one_and_warns (0, 9, x, -1, 1.5), test_a_bad_global_cap_means_no_cap_and_warns (0, -5, x, 2.5), both empty-value tests (no warning)
- Bounded concurrency: test_concurrent_runs_are_bounded_after_the_primary_and_every_episode_publishes. In-flight count is measured around run_pipeline, and the TTS yields so runs really interleave. Checks max == 2, saw exactly 2, primary ends first, one episode and one run row each
- Stories first: test_the_stories_are_built_alone_when_the_primary_fails_before_cluster. The builder runs with shared=True and nothing starts between its start and its end; the rest run shared=False
- Rerun: test_a_rerun_with_concurrency_changes_nothing (same episode rows, same audio sha256, second run started_from=published)
- Global cap: test_the_global_cap_skips_every_other_listener_and_alerts_once (run rows, exit 1, outcome line, 1 ntfy via MockTransport); at concurrency 2 also by test_the_global_cap_under_concurrency_skips_everyone_after_the_primary (added)
- One alert per date: same test (rerun sends none, next date alerts, table holds one row per date); unset writes nothing: unset-settings test asserts global_cap_alerts is empty
- Spend across listeners: test_global_spend_sums_every_listener_for_the_date_only, test_the_global_cap_is_reached_at_exactly_the_cap; plus test_a_second_date_is_capped_by_its_own_spend_only (added, end to end)
- Broken cap: test_a_broken_cap_check_costs_no_episode, test_a_broken_alert_insert_costs_no_episode
- Isolation (EI-4): test_concurrency_gives_each_listener_what_a_sequential_run_gives_them, but there every guest got identical segments, so a swap between listeners would not have shown. Now also proven by test_under_concurrency_each_listener_airs_only_their_own_picks (added)
- Migration 0024: test_migration_0024_adds_a_table_and_downgrades (rows in daily_spend, downgrade, then upgrade); alembic step in test.sh
- Timing: information only; the impl report gives 47.8s at 1 and 32.4s at 2 (not re-measured)
- Compose: LISTENER_CONCURRENCY "2" only on `worker` (not check/oneshot/web), comment cites DESIGN 18.8 and EAR-47
- README: run order, concurrency, global cap and alert, and both settings rows present

Tests added:
- tests/test_run_concurrency_more.py: per-listener exclude rules make guests' episodes differ, then concurrency 2 must air exactly what a sequential run does, with no guest airing its excluded story; the global cap at concurrency 2 (all 4 skipped, 1 alert without the topic, outcome names guest1); the outcome names the first failure in id order when a later listener fails first, and a concurrent failure does not stop another listener; yesterday's spend does not count toward today's cap

Failures: none in the final run. My new isolation test failed twice on its own setup before the final run: episodes hold 3 stories, and TRUNCATE CASCADE on episodes also empties preferences. Both were fixed in the test, and no product failure was found.

Beyond the brief:
- Low: in run_concurrently, an exception that is neither PipelineError nor OperationalError leaves the anyio task group and cancels the sibling run mid-stage, then skips the alert and the audio cleanup. Today's sequential loop also aborts on such an error, so this is no regression.
- Low: the alerts row is inserted before ntfy is sent. If the send fails, that date is never alerted again. The spec orders it this way.
Notes: one suite run takes about 11 min; no flakes were seen in 4 runs.

## Round 2 (after fix round 1)

Status: PASS
Suite: scripts/test.sh, 1616 passed, 0 skipped, 0 failed (27 deselected by config). Last line: `== all checks passed`

- EI-11 blocker fixed: `_main` (run.py:398-402) uses today's `"cluster" in result.stages_run` at concurrency 1 and `_built_stories` only above 1, matching amended spec step 3 and HEAD's loop.
- Rerun rule proven by test_a_rerun_with_unset_settings_lets_the_next_listener_build_the_stories (guest `shared=True`) and test_a_rerun_at_concurrency_two_skips_the_stories_for_the_next_listener (guest `shared=False`).
- Both can fail. Checked with a temporary test file (run narrowed, then deleted, not committed): (a) with `_built_stories` patched to the old cluster-only rule at concurrency 2, the guest started `shared=True`, so the concurrency-2 test would fail; (b) the primary's rerun result is `started_from=published` and `_built_stories` returns True for it, so an unset run using the new rule would start the guest `shared=False` and the unset test would fail. Same scenario, opposite expected flags: any rule that ignores the mode fails one of them.
- README.md:66 now ends "... covers it."
Tests added: none kept.
Failures: none.
Beyond the brief: unchanged from round 1. The stale comment at run.py:389-390 still describes the started-past-`cluster` rule as applying always (cosmetic).
