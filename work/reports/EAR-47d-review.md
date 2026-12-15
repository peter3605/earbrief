# EAR-47d review report

Verdict: PASS
Summary: `GLOBAL_DAILY_SPEND_CENTS: "300"` moves from `worker` and `tick` into the shared `&settings`
block, so `jobs` (first episodes) gets the same cap. The two EAR-47c tests now cover `jobs` as well,
and the README is updated. It is a small, correct config change that fits the brief exactly.
Reviewer's own run: `scripts/test.sh tests/test_public_site_claims.py tests/test_delivery_tick.py
tests/test_deploy_box.py` gave 107 passed, last line `== all checks passed`.

Done when (no separate tester this run):
- Appears once, in `&settings`: box/docker-compose.box.yml:69 is the only occurrence. Checked by
  reading the file. No test asserts "exactly once" (see the Note).
- worker/tick/jobs resolve to 300 through RunLimits, and losing it fails:
  `test_the_box_sets_a_positive_global_daily_spend_cap[...]` and
  `test_the_box_spend_cap_is_300_cents_as_run_reads_it[...]` are parametrized over all three.
  - A service-level `""` fails both tests (`isdecimal`, then `None != 300`).
  - Dropping `<<: *settings` from `jobs` raises KeyError.
  - Any other value fails the 300 assertion.
  - The EI-11 assertion (unset means None) is kept. These tests can fail.
- tick/worker equality: tests/test_delivery_tick.py is unedited and passes. Both environments still
  merge the same keys.
- Other services: confirmed. The only reader is `RunLimits.from_env()` (src/earbrief/run.py:164).
  Its callers are `_run_morning` (run.py:576) and `jobs._run_next_command` (jobs.py:551).
  - `dry_run()` (run.py:273) never builds RunLimits.
  - `web`, `guards` (check, check-tick) and `oneshot` (alembic) never touch it.
- README: rows at README.md:1463 and :1530 updated. The code default still says "none: no global cap".
  docs/shared-box.md does not name the cap.

Findings:
- [Note] tests/test_public_site_claims.py:83: nothing tests that the key appears only once. A
  leftover duplicate `"300"` on `worker` would still pass. It is harmless at the same value, and the
  300 assertion catches any drift, so no action is needed.
- [Note] box/docker-compose.box.yml:65-69: `web`, `check`, `check-tick` and `oneshot` now receive the
  variable but never read it, so their behaviour is unchanged. The comment says so.

Invariants checked: EI-3 (the cap reaches the jobs path; no new provider path), EI-11 (the code
default is unchanged; services that build no episode behave as before), EI-1/EI-2 (no threshold is
loosened; the value is unchanged at 300). All hold.
For the orchestrator: none. As the brief says, remove the "Before you do (EAR-47c review)" warning
from the EAR-59 item in docs/checklists/after-merge.md:46, and reword line 72 ("300 for `worker`
and `tick`") to say it is shared by every service that builds an episode.
