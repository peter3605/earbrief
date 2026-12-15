# EAR-B29b implementation report

Status: BLOCKED
Summary: Code and tests are done and the lint is fixed. The narrowed run and shards 1 and 2 pass. Shard 3/5 hit the 600000 ms foreground timeout, so I stopped it (rule 13) and did not run shards 4 and 5.

Files changed:
- src/earbrief/metrics.py (changed): `_RATING_DAYS` reads `SIGNALS_CTE` (listener 1, `:rated_before` NULL, UTC date of `at`); `collect` binds the parameters; the two over-long lines are wrapped (comment at 254, `rated_on` now built from a `signal_days` variable).
- src/earbrief/web/templates/metrics.html (changed): caption "by the signals so far (story thumbs, and the app's completes and skips). It fades out over N signals."; aria-label ends "by signals".
- tests/test_metrics.py (changed): two new tests (app completes/skips move the seed on their day and a thumb counts once; a guest's thumbs and events do not move the primary seed); caption and aria-label assertions added to `test_metrics_renders_an_empty_history`; two `text(...)` calls reformatted for `ruff format`.

Done when:
- App complete/skip move the curve, thumb counts once, start/stop nothing: met by `test_app_completes_and_skips_move_the_seed_on_their_day_and_a_thumb_counts_once` (passed in the narrowed run).
- Guest thumbs and events do not move the primary curve (EI-4): met by `test_a_guests_thumbs_and_events_do_not_move_the_primary_seed` (passed).
- Existing seed-curve tests unchanged: passed in the narrowed run.
- Caption and aria-label wording: met by `test_metrics_renders_an_empty_history` (passed).
- Full run `--shard N/5`, N = 1..5: NOT complete (shards 3, 4, 5 have no passing run).

Tests (each run was its own foreground call; last line quoted):
- scripts/test.sh tests/test_metrics.py tests/test_signals.py tests/test_profile.py: 87 passed, 0 skipped, 0 failed. Last line: `== all checks passed`
- scripts/test.sh --shard 1/5: Last line: `== all checks passed`
- scripts/test.sh --shard 2/5: 634 passed (578.89s). Last line: `== all checks passed`
- scripts/test.sh --shard 3/5: did not finish within 600000 ms. I stopped it with TaskStop. No last line.
- scripts/test.sh --shard 4/5, 5/5: not run.

Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none. The only unplanned edit was reformatting two `text(...)` calls in tests/test_metrics.py after `ruff format` flagged them. Behaviour is unchanged.

Needs Peter / orchestrator: shard 2 took 9m38s, and shard 3 went past 10 minutes. The 10-minute shard budget (EAR-69) looks tight on this machine, or the machine is loaded. Resume point: run `scripts/test.sh --shard 3/5`, then 4/5 and 5/5, each in its own foreground call. A green CI run on the pushed commit would also stand in (rule 14).

Questions for the orchestrator: Should shards 3 to 5 be rerun, or does CI stand in for them?
