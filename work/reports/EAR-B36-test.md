# EAR-B36 test report

Status: PASS
Suite: scripts/test.sh tests/test_shell_scripts.py tests/test_record_missing_only.py tests/test_shards.py (ruff check, ruff format, alembic, pytest), 59 passed, 0 skipped, 0 failed
Last line: == all checks passed

Done when:
- Every scripts/*.sh and box/deploy-box.sh shellchecked, one case each: proven by test_script_passes_shellcheck[test.sh|record-replies.sh|ios-test.sh|deploy-box.sh] (4 cases, local shellcheck 0.12.0, all clean)
- Finding fails the helper; four scripts collected; new script collected without code changes: proven by test_new_script_is_collected_and_finding_fails (tmp_path `rm $1`, asserts non-zero and SC2086) and test_collection_includes_known_scripts
- Missing shellcheck fails under CI, skips otherwise: proven by test_missing_shellcheck_fails_in_ci and test_missing_shellcheck_skips_locally (monkeypatch shutil.which and CI)
- Old record-replies-only test gone: checked in the diff; test, docstring line and unused imports (os, shutil, subprocess) removed; no other shellcheck call under tests/
- README updated: entry after the sharding section says what is linted, by which test, and that CI fails without shellcheck
- Narrowed run with ruff check and ruff format: passed, last line above

Tests added:
- tests/test_shell_scripts.py: test_collection_takes_only_the_scoped_scripts (sorted scripts/*.sh then box/deploy-box.sh; excludes scripts/*.py, nested scripts/sub/*.sh and other box/*.sh; clean scripts pass the helper)

Failures: none

Beyond the brief:
- scripts/record-replies.sh line 17 has `# shellcheck disable=SC1091` with no reason comment, which the brief's rule for directives would require. Pre-existing (not touched by this change). Low: cosmetic.
Notes: script changes: none were needed (no findings at 0.12.0). CI's runner may be newer and could flag something new; that shows up as a failing case naming the script.
