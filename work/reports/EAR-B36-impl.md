# EAR-B36 implementation report

Status: DONE
Summary: tests/test_shell_scripts.py shellchecks every scripts/*.sh and box/deploy-box.sh, one parametrized case per file (skips locally without shellcheck, fails under CI). Fix round 1 added the SC1091 reason comment and repo-relative case ids.

Files changed:
- tests/test_shell_scripts.py (new): glob-based shellcheck tests, cases named by repo-relative path
- tests/test_record_missing_only.py (changed): removed the record-replies-only shellcheck test
- scripts/record-replies.sh (changed): reason comment above `# shellcheck disable=SC1091`
- README.md (changed): short entry on the shellcheck coverage

Done when: all items met by tests/test_shell_scripts.py (unchanged by this round except case ids).

Tests: scripts/test.sh tests/test_shell_scripts.py tests/test_record_missing_only.py tests/test_shards.py, 59 passed, 0 skipped, 0 failed
Last line: == all checks passed
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none

## Fix round 1
- Added "# .env is created per machine and is not in the repo, so shellcheck cannot follow it" above the SC1091 directive in scripts/record-replies.sh.
- Parametrized ids now use the path from the repo root (e.g. `scripts/test.sh`, `box/deploy-box.sh`); wrapped the decorator to satisfy ruff E501.
- Reran the narrowed command above; last line `== all checks passed`.
