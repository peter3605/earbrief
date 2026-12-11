# EAR-64 implementation report (fix round 1)

Status: DONE
Summary: Staging check before production deploy (original build) plus the review's three fixes: `AWS_REGION` exported in `main`, the failure alert as a plain `docker run` (no compose `alert` service), and staging web logs printed before `down -v` on a `web` or `probe` failure.

Files changed:
- box/deploy-box.sh (changed): `export AWS_REGION` moved to the top of `main` (removed from `render_env`); alert via `docker run --rm -e NTFY_TOPIC "$IMAGE"`; `logs --no-color --tail=80 web` before `down` on web/probe failure.
- box/docker-compose.staging.yml (new): `alert` service removed; comment updated.
- docs/shared-box.md (changed): failure paragraph says web/probe failures also print the web's last 80 log lines.
- tests/test_deploy_box.py (new): stub aws logs the region; stub docker matches `python -m earbrief.staging alert` and has `STUB_WEB_RC`; four new tests below.
- src/earbrief/staging.py, tests/test_staging.py, .github/workflows/image.yml, README.md, docs/decisions/0022, docs/specs/staging.md: unchanged this round (earlier work stands).

Done when (fix round items):
- AWS_REGION set for every SSM call: test_every_aws_call_has_a_region (unconfigured and failing-worker runs).
- Alert sent without a staging .env: test_alert_needs_no_staging_env_file (no `--env-file`, `--step render`).
- Web logs before down: test_web_logs_printed_before_down_on_web_or_probe_failure (web, probe); test_no_web_logs_for_worker_failure.
- All earlier tests, including the tester's additions, still pass.

Tests: scripts/test.sh tests/test_staging.py tests/test_deploy_box.py tests/test_guards.py, 65 passed, 0 skipped, 0 failed. Last line: `== all checks passed`
Migrations: none
Paid calls: none
Tests whose expected result changed (only the compose `alert` service made obsolete):
- test_compose_forces_fakes_and_blank_topic: services set is now web/reset/migrate/worker; every service has blank NTFY_TOPIC; the `alert` special case and profile check removed.
- assert_failed_before_production, test_alert_gets_the_topic_by_environment, test_passing_check_runs_in_order_before_production: alert line matched as `python -m earbrief.staging alert` (a `docker run` line) instead of `... alert python -m ...`; the passing test asserts no alert line.
- The docker stub's alert matcher changed the same way.
Deviations from the brief: none (timeout-minutes 30 to 40 in image.yml is the earlier reported deviation).
Questions for the orchestrator: none. The review's notes (render_env errexit in the `if !` subshell; `reset` reading the URL via os.environ) were not changed; the checklist file docs/checklists/apps-infra/EAR-64.md is the orchestrator's.
