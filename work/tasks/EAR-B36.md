# EAR-B36: Lint every scripts/*.sh with shellcheck in CI

Story: https://www.notion.so/431074d920fe8158987af7eaad87cc0b
Depends on: none

## Goal
Every shell script under `scripts/` is linted by shellcheck on every CI run, alongside
`box/deploy-box.sh`, and a new script is picked up without editing a workflow. Today only
`box/deploy-box.sh` (in `image.yml`) and `scripts/record-replies.sh` (one pytest) are linted.

## Context to read
- `work/stories.md`, "EAR-B36": done-when and notes. The story says: widen the existing test *or*
  replace it with a CI step, not both.
- `tests/test_record_missing_only.py`, `test_record_replies_script_passes_shellcheck`: the pattern
  (skip locally if shellcheck is absent, fail when `CI` is set). `scripts/test.sh` exports `CI=1`, and
  GitHub's `ubuntu-latest` runner ships shellcheck, so CI's `uv run pytest` step already runs it.
- `.github/workflows/image.yml`, step "Shellcheck the deploy script": leave it as it is (it gates the
  image build on its own workflow).
- `scripts/shards.py`: new test files are sized automatically; nothing to register.
- `README.md`, the section that lists the test commands / what `scripts/test.sh` runs.

## What to build
Decision (orchestrator): **widen the pytest, no new workflow step.** One mechanism, run by both CI
and `scripts/test.sh`.

- New `tests/test_shell_scripts.py` (docstring listing what it covers). It collects
  `scripts/*.sh` and `box/deploy-box.sh` by glob at collection time, relative to the repo root, and
  runs `shellcheck` on each, one parametrized case per file with the file name as the id. A finding
  fails the case and prints shellcheck's output. If shellcheck is missing: `pytest.fail` when `CI`
  is set, `pytest.skip` otherwise (same as today).
- A case that proves the glob works: the collected set includes `test.sh`, `record-replies.sh`,
  `ios-test.sh` and `box/deploy-box.sh`, and a temporary `.sh` with a known finding (e.g. an
  unquoted `$1` in `rm $1`, SC2086) written under `tmp_path` and passed through the same lint
  helper fails. Keep the collection function taking a root so it can be tested.
- Remove `test_record_replies_script_passes_shellcheck` from `tests/test_record_missing_only.py`
  and its docstring line, and any imports only it used.
- Fix any finding in the scripts themselves. A `# shellcheck disable=SCnnnn` directive is allowed
  only with a comment on the same or previous line saying why. Local shellcheck is 0.12.0 and finds
  nothing today; CI's runner may be newer (it flagged SC2015 in EAR-64). If you see a finding,
  fix it without changing the script's behaviour.
- Run shellcheck with default options (as `image.yml` does), from the repo root. If a script
  `source`s another file and shellcheck needs `-x` or a `# shellcheck source=` directive, use the
  directive.
- README: one short entry where the checks `scripts/test.sh` runs are described: every
  `scripts/*.sh` and `box/deploy-box.sh` are shellchecked by `tests/test_shell_scripts.py`, and
  CI fails if shellcheck is missing.

## Out of scope
- A new CI step or workflow, or changing `image.yml`.
- Linting `box/*.sh` other than `deploy-box.sh`, or shell snippets inside workflows.
- Any behaviour change to the scripts.

## Done when
- [ ] Every `scripts/*.sh` and `box/deploy-box.sh` is shellchecked, one case each, in
      `tests/test_shell_scripts.py`.
- [ ] A script with a finding fails the lint helper (tmp_path test), and the collection includes
      the four named scripts; a new `scripts/*.sh` would be collected without code changes.
- [ ] Missing shellcheck fails under `CI` and skips otherwise (test with `monkeypatch` on
      `shutil.which` and the `CI` variable).
- [ ] The old record-replies-only test is gone (no duplicate lint).
- [ ] README updated.
- [ ] `scripts/test.sh tests/test_shell_scripts.py tests/test_record_missing_only.py tests/test_shards.py`
      passes (narrowed run, rule 14); quote its last line. Also run `ruff check` and
      `ruff format --check` through it.

## After merge (Peter)
none

## Paid calls
none

## Invariants
EI-3: the test calls no provider. Nothing else.

## Changes
- 2026-12-09, fix round 1 (from work/reports/EAR-B36-review.md, notes 2 and 3): add a one-line reason
  comment above `# shellcheck disable=SC1091` in `scripts/record-replies.sh` (the story's done-when:
  directives only with a comment saying why), and name the parametrized cases by their path from the
  repo root (`scripts/test.sh`, `box/deploy-box.sh`) instead of the file name. No other change.
