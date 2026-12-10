# EAR-47c test report

Status: PASS
Suite: scripts/test.sh tests/test_public_site_claims.py tests/test_delivery_tick.py tests/test_deploy_box.py tests/test_legal_pages.py tests/test_run.py, 187 passed, 0 skipped, 0 failed
Last line: `== all checks passed`
(These are all the tests that read the compose file: `grep -rln docker-compose.box tests` lists test_legal_pages, test_delivery_tick, test_deploy_box and test_public_site_claims.)

Done when:
- worker and tick both set "300", and tick/worker environments are equal: I read the diff
  (box/docker-compose.box.yml lines 128 and 159). The exact value is proven by the new
  test_the_box_spend_cap_is_300_cents_as_run_reads_it[worker|tick]. Equality is proven by
  test_delivery_tick.py::test_the_box_compose_has_the_two_hourly_services_and_sets_no_flag, which
  fails if only one service sets the cap.
- A test fails if either service stops setting a positive cap: proven by
  test_the_box_sets_a_positive_global_daily_spend_cap[worker|tick]. If the key is missing it raises
  KeyError, and 0, negative or text values fail `isdecimal() and > 0`. The test reads the YAML
  through the `<<: *settings` merge. The old premise test was replaced, not just deleted, as the
  brief says.
- README's settings row (line 1463) and EAR-47 section (line 1530) say the box sets 300. I checked
  them by reading. The code default stays "none: no global cap", and no other README text still says
  "not set on the box".
- The narrowed scripts/test.sh run passes: see the last line above.

Tests added:
- tests/test_public_site_claims.py: test_the_box_spend_cap_is_300_cents_as_run_reads_it
  [worker, tick]. It takes the box's value, passes it through `RunLimits.from_env` in run.py and
  checks that the cap is 300. Unsetting the variable gives None (EI-11: no cap in code). This shows
  that run.py honours the value. It does not just look like an integer.

Failures: none

Beyond the brief: none. src/ is unchanged, so EI-11 and decision 0008 (the cap is checked only
before listeners after the primary's run) are untouched.
Notes: the suite took about 4 minutes. The `timeout` shell command is missing on macOS, so I ran
the suite without it.
