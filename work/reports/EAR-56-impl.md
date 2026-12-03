# EAR-56 implementation report

Status: DONE
Summary: The morning run now runs the primary alone, then one listener at a time until the day's stories are built, then up to LISTENER_CONCURRENCY at once, each on its own connection. GLOBAL_DAILY_SPEND_CENTS skips later listeners before they start, with a run row, outcome line and one alert per date kept in global_cap_alerts.

Files changed:
- src/earbrief/run.py (changed): RunLimits, _Morning (cap check, skip, concurrent runs, alert), new run order, stories-built detection
- src/earbrief/guards.py (changed): GLOBAL_CAP_STAGE, global_spent_cents, global_cap_reached
- migrations/versions/0024_global_cap_alerts.py (new): adds global_cap_alerts; downgrade drops it
- tests/test_run_concurrency.py (new): all tests for this brief
- box/docker-compose.box.yml (changed): LISTENER_CONCURRENCY "2" on worker, comment cites 18.8 and EAR-47
- README.md (changed): morning run section and the two settings rows (in the spend cap table)

Done when:
- Unset settings mean today: existing test_run/test_guards unchanged and pass; test_unset_settings_run_every_listener_one_after_another_in_id_order, test_both_settings_unset_mean_todays_run
- Bad values: test_a_bad_concurrency_means_one_and_warns, test_a_bad_global_cap_means_no_cap_and_warns, the empty-value tests
- Bounded concurrency: test_concurrent_runs_are_bounded_after_the_primary_and_every_episode_publishes
- Stories first: test_the_stories_are_built_alone_when_the_primary_fails_before_cluster
- Rerun: test_a_rerun_with_concurrency_changes_nothing
- Global cap: test_the_global_cap_skips_every_other_listener_and_alerts_once
- One alert per date: same test (rerun, other date); unset writes nothing: first sequential test checks global_cap_alerts is empty
- Spend across listeners: test_global_spend_sums_every_listener_for_the_date_only, test_the_global_cap_is_reached_at_exactly_the_cap
- Broken cap: test_a_broken_cap_check_costs_no_episode, test_a_broken_alert_insert_costs_no_episode
- Isolation: test_concurrency_gives_each_listener_what_a_sequential_run_gives_them
- Migration 0024: test_migration_0024_adds_a_table_and_downgrades (with existing rows)
- Timing (info only, one-off script, not committed): 10 listeners, fake providers, 47.8s at concurrency 1, 32.4s at 2
- Compose and README: done as above

Tests: scripts/test.sh, 1610 passed, 0 skipped, 0 failed (27 deselected by config)
Last line: == all checks passed
Migrations: 0024: adds global_cap_alerts (date PK, sent_at); downgrade drops it, tested
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief:
- A listener whose episode is already published is never skipped by the cap (it spends nothing; skipping would turn a published episode into a reported failure on rerun).
- Concurrency 1 uses the shared connection (as today); only concurrency above 1 opens a connection per run.
- The settings rows sit in the spend cap table under "Alarms", as there is no separate settings table for the run.
Questions for the orchestrator: none

## Fix round 1

- Blocker (EI-11): in `_main` (src/earbrief/run.py) the shared-stories rule now depends on the mode. With `LISTENER_CONCURRENCY` at 1 it is today's `"cluster" in result.stages_run`. `_built_stories` is used only above 1.
- Two rerun tests in tests/test_run_concurrency.py (primary published, guest failed earlier): concurrency unset, the guest starts with `shared=True` (`test_a_rerun_with_unset_settings_lets_the_next_listener_build_the_stories`); concurrency 2, `shared=False` (`test_a_rerun_at_concurrency_two_skips_the_stories_for_the_next_listener`).
- README line 66 now ends "covers it."
- Nothing else changed.
- Last line of the final `scripts/test.sh`: `== all checks passed`
