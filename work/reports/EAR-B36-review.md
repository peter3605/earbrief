# EAR-B36 review report

Verdict: PASS
Summary: New tests/test_shell_scripts.py shellchecks scripts/*.sh and box/deploy-box.sh by glob, one
parametrized case per file, through one helper that fails under CI and skips locally when shellcheck
is missing. The record-replies-only test, its docstring line and its imports are gone; README has a
short entry. Test-only and docs change, nothing reaches the box. Matches the brief's decision (widen
the pytest, no new workflow step); image.yml untouched.

Findings:
- [Note] tests/test_shell_scripts.py:42: the `else str(script)` branch is never taken (every caller
  passes a script under cwd). `str(script.relative_to(cwd))` alone would read more simply. No action needed.
- [Note] tests/test_shell_scripts.py:50: ids use `p.name`, so a future `scripts/deploy-box.sh` would
  share an id with `box/deploy-box.sh`. pytest de-duplicates ids, so nothing breaks; using the
  repo-relative path as the id would avoid this.
- [Note] scripts/record-replies.sh:17: `# shellcheck disable=SC1091` has no reason comment, which the
  brief's directive rule asks for. Older than this change (tester flagged it too); adding
  "# .env is created per machine and is not in the repo" on the line above is a one-line follow-up.
- [Note] CI's ubuntu-latest shellcheck may be newer than the local 0.12.0 (it flagged SC2015 in EAR-64).
  CI sets `CI=true` and runs `uv run pytest`, so a new finding shows up as a failing case named after
  the script. Under rule 14, the green CI run on the pushed commit is the real check for this story.

Checked: CI runs these cases (ci.yml `uv run pytest`, GitHub sets CI); shellcheck runs from the repo
root with default options, as image.yml does; the tmp_path test would fail if the helper ignored
shellcheck's exit code or the glob stopped finding new scripts; the CI/skip tests monkeypatch
`shutil.which` and `CI` as the brief asks; no duplicate lint is left under tests/; module docstring
and type hints follow docs/conventions.md; no new dependency.

Invariants checked: EI-3 (no provider call, only a local subprocess to shellcheck), EI-9, EI-10 (no
migration), EI-11 (no setting, no runtime code) all hold
For the orchestrator: confirm the CI run on the pushed commit is green before you mark EAR-B36 done.
A newer shellcheck there could flag a script, and that would be a fix for this story. The SC1091
reason comment could be added in the same commit if you want the brief's directive rule followed
everywhere.
