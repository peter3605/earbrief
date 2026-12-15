# EAR-64 review report (fix round 1)

Verdict: PASS
Summary: All three round-0 findings are fixed as the amended spec describes, and each fix has a test that would fail if the fix were reverted. The orchestrator's apps-infra checklist agrees with the code. The narrowed suite passes on my own run (`scripts/test.sh tests/test_staging.py tests/test_deploy_box.py tests/test_guards.py`: 68 passed, `== all checks passed`).

Round-0 findings:
- [Blocker] AWS_REGION missing before the staging SSM calls: FIXED. Exported in `main` (box/deploy-box.sh:49) before step 0 and therefore before 0b, and removed from `render_env`. test_every_aws_call_has_a_region and test_preset_aws_region_is_kept prove it.
- [Should fix] the alert needed the staging .env: FIXED. It is now `docker run --rm -e NTFY_TOPIC "$IMAGE" python -m earbrief.staging alert` (:275). The image has no ENTRYPOINT, so `python` runs directly. `alert` needs no DATABASE_URL, because `database_url()` is read only inside `reset`. The compose `alert` service is gone, which matches the spec. Two tests cover this, including the first-deploy case with no staging/.env.
- [Should fix] staging web logs lost on a web/probe failure: FIXED. `logs --no-color --tail=80 web` runs before `down` (:253-256), and docs/shared-box.md says so. Tests cover web and probe, and show that a worker failure prints no web logs.

Checklist docs/checklists/apps-infra/EAR-64.md against the code:
- Parameter names `/earbrief/staging/DATABASE_URL` and `/earbrief/staging/FEED_TOKEN` match `staging_check` (:181, :188) and its required list (:213). The order (document timeout, then database, then FEED_TOKEN, then DATABASE_URL last) is right: DATABASE_URL is the switch.
- The database name `earbrief_staging` passes `refusal` (it ends in `_staging`). The `postgres://...?sslmode=require` URL is normalized by `database_url()`, as in production.
- Vector: migration 0001 runs `CREATE EXTENSION IF NOT EXISTS vector`, and reset's `DROP SCHEMA public CASCADE` drops it each time. So the step-3 proof that the login can create the extension is the right gate, and so is its "stop, don't grant rds_superuser".
- The apps-infra references hold: deploy.tf:46 is `timeoutSeconds = "900"` in the deploy document, and the SQL mirrors create-app-db.sh. The check section's expected lines, container names and volume name match the code. NOLOGIN fails at `reset`.

Findings:
- [Note] box/deploy-box.sh:275: the alert container gets only NTFY_TOPIC, so it always posts to the default `https://ntfy.sh`. Production sets no NTFY_SERVER today, so this is correct now. If one is ever added to SSM, pass it by name as well (`-e NTFY_SERVER`).
- [Note] Timing: a pass can take 1500 s of staging in the worst case (4x180 + 600 + 180). Production steps 3 and 4 have no `timeout`, so a pathological deploy could reach the 1800 s document limit inside production steps 3-5, after `.env` is rewritten. Real times are far lower. If it ever matters, put the staging budget, or `timeout` on steps 3-4, under the limit.
- [Note] box/deploy-box.sh:213: carried from round 0. `render_env` runs in an `if !` subshell, so errexit is off there. Every SSM and validation path uses an explicit `|| fail`, so this is low risk.

Invariants checked: EI-3, EI-9 hold (fakes, a blank fallback and the local segment off are forced in `environment`; the alert container gets only the topic). EI-8 holds (topic passed by name, the tests assert it is in no argv or output, the token is scrubbed, `.env` is mode 600). EI-10 holds (no migration; reset is guarded by the flag and the suffix). EI-11 holds (with the parameter unset, the region is set and the deploy runs steps 1-6 as before; any staging failure exits before step 1). EI-4 and EI-5 do not arise.
For the orchestrator: none. The checklist and the after-merge entry are consistent with the code.
