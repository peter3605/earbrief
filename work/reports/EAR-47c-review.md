# EAR-47c review report

Verdict: PASS
Summary: The box compose file sets GLOBAL_DAILY_SPEND_CENTS "300" in both `worker` and `tick` with
the comment the brief asks for. The old premise test is replaced by a YAML-parsed check that fails if
either service drops the cap, and the README's two places now say the box sets 300. `src/` and pages
are untouched. The change is small, matches the brief and is safe to deploy.

Findings:
- [Note] tests/test_public_site_claims.py:87,358: `import yaml` is inside two functions. Every other
  test file imports it at module top (test_delivery_tick.py:31, test_deploy_box.py:24). No action
  needed, but a top-level import would match the rest of the suite.
- [Note] tests/test_public_site_claims.py:83 and :353: the tester's
  `test_the_box_spend_cap_is_300_cents_as_run_reads_it` covers everything the implementer's
  positive-integer test does, and pins 300 as well. If Peter later re-measures and changes the
  value, only the 300 assertion needs editing. Both tests can stay.
- [Note] README.md:1530: the edited bullet line is now about 170 characters, in a section that
  is otherwise wrapped at about 100. This is cosmetic only.
- [Note] tests/test_public_site_claims.py:30: `_box_sets` is still used by three other tests, so
  removing the old test left no dead helper.

Invariants checked: EI-11 (code default unchanged: run.py:164-176 still treats unset or invalid as
no cap, and the new test asserts that unset gives None), EI-3 (a cap only adds a stop; run.py:693
never caps the primary, as decision 0008 says), EI-1/EI-2 (no credibility rule or threshold touched),
EI-8 (no secrets; the value is a non-secret setting in compose, as CLAUDE.md requires), EI-10 (no
migration). All hold.
For the orchestrator: the `jobs` service (box/docker-compose.box.yml:177-186, first-episode jobs)
also enforces the global cap (src/earbrief/jobs.py:357, `limits.global_cap_cents`), but it only gets
`<<: *settings`, so it runs with no cap. The brief put other services out of scope, and
FIRST_EPISODE_JOBS is unset on the box, so nothing binds today. Before the jobs timer is turned on,
`jobs` should also get `GLOBAL_DAILY_SPEND_CENTS: "300"`, or the cap should move into `*settings`.
Otherwise first-episode jobs will bypass the launch guard. This is worth a follow-up brief or a line
in after-merge.md next to the FIRST_EPISODE_JOBS item.
