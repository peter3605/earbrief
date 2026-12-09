# EAR-54 test report (round 3)

Status: PASS
Suite: scripts/test.sh (full), pytest 1520 passed, 0 skipped, 0 failed (27 deselected by default);
email Worker skipped 0. Last line: `== all checks passed`

Changes from review round 1 (brief "## Changes"), checked by reading the tests and code:
- Mail after commit: test_the_link_is_mailed_after_the_commit overrides get_tx with a generator that
  records "commit" after its yield, keeping `Depends(get_tx, scope="function")` from app.py:333, and
  asserts events == ["commit", "send"]. An inline send would give ["send", "commit"], so the test can fail.
- hide_parameters: test_the_web_engine_hides_statement_parameters builds the real engine (no
  connection) and asserts engine.hide_parameters is True; test_the_admin_engine_hides_statement_parameters
  records create_engine's kwargs (KeyError/False if missing). Both can fail.
- Per-scope cleanup: test_allow_deletes_expired_events_for_every_key_in_its_scope expects the rows
  [("other","old-key"), ("s","new-key")]. A per-key delete would leave ("s","old-key") and an
  unscoped delete would remove ("other","old-key"), so the test can fail.
- test_allow_counts_per_key_inside_the_window: the final count changed from 2 to 1. That follows from the spec's
  per-scope cleanup and does not weaken the test, because the per-key counting asserts are unchanged.
- README: the accounts bullet is now below the `uv run pytest tests/test_sample.py` line (nit: a stray
  blank line was added before that line, and the bullet's own `uv run pytest` line has no indent).

Done when: earlier items as in round 2 (all proven); the three changes are proven as above;
"scripts/test.sh passes" is met (last line above).

Tests added: none this round.
Failures: none
Beyond the brief: none.
Notes: pytest took 6m41s. An earlier round-3 run was cut off by an early hand-back; this report replaces that FAIL.
