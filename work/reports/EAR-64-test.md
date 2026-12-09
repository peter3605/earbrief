# EAR-64 test report (fix round 1)

Status: PASS
Suite: scripts/test.sh tests/test_staging.py tests/test_deploy_box.py tests/test_guards.py, 68 passed, 0 skipped, 0 failed. Last line: `== all checks passed` (65 before my 3 additions)

Changes (fix round 1, spec amended), each with a test that could fail:
- `AWS_REGION` exported in `main` before step 0b: proven by test_every_aws_call_has_a_region. The aws stub logs `region=${AWS_REGION:-unset}`, the fixture builds the env from scratch, and the unconfigured and failing-worker runs both cover the staging path read and the NTFY_TOPIC read. The old code (export only inside the `render_env` subshell) fails it. Also added test_preset_aws_region_is_kept.
- Alert is `docker run --rm -e NTFY_TOPIC "$IMAGE" ...` and works with no staging `.env`: proven by test_alert_needs_no_staging_env_file plus my test_render_failure_alert_uses_the_image_and_topic_with_no_staging_env. Mine asserts that `staging/.env` does not exist, the exact `docker run --rm -e NTFY_TOPIC <IMAGE> python -m earbrief.staging alert` prefix, `--sha` and `--step render`, that the topic reaches the alert's environment, and that the topic is in no argv or output.
- `logs --tail=80 web` before `down -v` on a web or probe failure: proven by test_web_logs_printed_before_down_on_web_or_probe_failure (both cases, with order checked) and test_no_web_logs_for_worker_failure. docs/shared-box.md line 63 says so.
- Earlier "Done when" items: still proven by the tests listed in round 0 (reset/probe/alert units, unconfigured, passing order, failing worker/probe/reset/migrate, SSM read error, SKIP_ONCE, compose file). All pass.
- shellcheck box/deploy-box.sh: clean (/opt/homebrew/bin/shellcheck).

Changed tests checked for weakening (the implementer's list matches the file):
- test_compose_forces_fakes_and_blank_topic: the `alert` exception is gone because the spec removed the service. It now requires exactly {web, reset, migrate, worker} and a blank NTFY_TOPIC on every service, which is stricter than before.
- assert_failed_before_production / test_alert_gets_the_topic_by_environment / the passing test: the alert matcher changed from the compose form to `python -m earbrief.staging alert`. The assertions themselves (`-e NTFY_TOPIC`, `--step`, `--sha`, no topic in argv) are unchanged, and the passing test still asserts that no alert ran. The spec change requires this, and nothing was weakened beyond it.

Tests added (tests/test_deploy_box.py; the docker stub's alert exit is now `${STUB_ALERT_RC:-0}`, additive):
- test_render_failure_alert_uses_the_image_and_topic_with_no_staging_env: the review's first-deploy case, end to end.
- test_failed_alert_does_not_change_the_outcome: spec step 6, "an alert failure is printed and does not change the outcome". The run still fails at `worker`, production is untouched and the warning is printed.
- test_preset_aws_region_is_kept: `${AWS_REGION:-us-east-1}` keeps a region that is already set.

Failures: none

Beyond the brief:
- Note (carried from the review, unchanged): `render_env` runs inside `if ! ( ... )`, so errexit is off there. A failed `mv` would print "rendered" and return 0. Low: every SSM and validation path uses an explicit `|| fail`.
- Note: the docs/checklists/apps-infra/EAR-64.md that docs/shared-box.md links to does not exist yet. It belongs to the orchestrator, per the review.
Notes: none
