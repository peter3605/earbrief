# EAR-B37: Move every GitHub Action off Node 20

Story: https://www.notion.so/437074d920fe81f7bc50ea0db31f15a2
Depends on: none

## Goal
Every action in `.github/workflows/` runs on its current Node 24 release, so GitHub stops forcing
Node 20 actions onto Node 24 and warning on every run.

## Context to read
- `work/stories.md`, "EAR-B37": done-when and notes.
- `docs/decisions/0026-action-versions-node24.md`: the version for each action, why, and the
  breaking changes already checked against our inputs. Do not look the versions up again.
- `.github/workflows/ci.yml`, `.github/workflows/image.yml`. `ci-gate.yml` has no `uses:`; leave it.

## What to build
Change only the version after `@` on these lines. Nothing else in any workflow file: no inputs,
comments, step names, ordering or whitespace.

| File | Line (today) | From | To |
|---|---|---|---|
| ci.yml | 41 | `actions/checkout@v4` | `actions/checkout@v7` |
| ci.yml | 50 | `astral-sh/setup-uv@v5` | `astral-sh/setup-uv@v10.4.2` |
| ci.yml | 74 | `actions/setup-node@v4` | `actions/setup-node@v7` |
| image.yml | 68 | `actions/checkout@v4` | `actions/checkout@v7` |
| image.yml | 108 | `docker/setup-buildx-action@v3` | `docker/setup-buildx-action@v4` |
| image.yml | 111 | `docker/build-push-action@v6` | `docker/build-push-action@v7` |
| image.yml | 147 | `actions/checkout@v4` | `actions/checkout@v7` |
| image.yml | 150 | `aws-actions/configure-aws-credentials@v4` | `aws-actions/configure-aws-credentials@v6` |
| image.yml | 157 | `aws-actions/amazon-ecr-login@v2` | unchanged (already Node 24) |
| image.yml | 160 | `docker/setup-buildx-action@v3` | `docker/setup-buildx-action@v4` |
| image.yml | 164 | `docker/build-push-action@v6` | `docker/build-push-action@v7` |

`setup-uv` is pinned to an exact release on purpose (decision 0026): no `@v10` tag exists.

## Out of scope
- Any other workflow change (inputs such as `prune-cache`, Node version 22, SHA pinning, Dependabot).
- README, docs, tests, `src/`. No test reads the workflows; the PR's own CI is the test.

## Done when
- [ ] `git diff --stat` touches only `ci.yml` and `image.yml`, and `git diff -U0` shows exactly the
      ten `uses:` changes above and nothing else (quote the diff's changed lines in the report).
- [ ] `grep -n "uses:" .github/workflows/*.yml` shows the "To" column (quote it).
- [ ] `scripts/test.sh tests/test_shell_scripts.py` (narrowed, per CLAUDE.md rule 14) ends with
      `== all checks passed`.
- [ ] After the orchestrator pushes: CI, ci-gate and the PR's image build pass with no Node 20
      annotation (the orchestrator checks this on the PR, not the implementer).

## After merge (Peter)
Added to `docs/checklists/after-merge.md`: the first image run on main signs in to AWS, logs in to
ECR, pushes and deploys with the new actions, with no Node 20 annotation.

## Paid calls
none

## Invariants
none
