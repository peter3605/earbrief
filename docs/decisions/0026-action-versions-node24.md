# 0026: GitHub Actions on their Node 24 majors; setup-uv pinned to an exact release

Date: 2026-12-15 · Story: EAR-B37 · Status: decided by the orchestrator.

## Context
GitHub runs Node 20 actions on Node 24 and warns. The story asks for every `uses:` in
`.github/workflows/` to be on the current major of its action that runs on Node 24, "still pinned to
a major as today". Each action's releases and its `action.yml` (`runs.using`) at the tag were read on
2026-12-15:

| Action | Today | Current | `runs.using` at the new ref | Breaking changes that touch our inputs |
|---|---|---|---|---|
| actions/checkout | v4 | v7 (7.0.1) | node24 | none (ESM rewrite; v6 moved persisted credentials to `$RUNNER_TEMP`) |
| actions/setup-node | v4 | v7 (7.2.0) | node24 | v5/v6 auto-cache only with a `packageManager` field; the repo has no root `package.json` and `email-worker/package.json` has none |
| astral-sh/setup-uv | v5 | v10.4.2 | node24 | v6 venv/`python-version` (unused), v9 `prune-cache` default false, v10 no auto-cache on `pull_request_target`/`workflow_run`/`release` (we set `enable-cache: true` and run on `push`/`pull_request`) |
| aws-actions/configure-aws-credentials | v4 | v6 (6.3.3) | node24 | v5 stricter boolean inputs (we pass none) |
| aws-actions/amazon-ecr-login | v2 | v2 (2.2.1) | node24 | none: already Node 24, unchanged |
| docker/build-push-action | v6 | v7 (7.4.0) | node24 | v7 removed `DOCKER_BUILD_NO_SUMMARY` / `DOCKER_BUILD_EXPORT_RETENTION_DAYS` (we set neither) |
| docker/setup-buildx-action | v3 | v4 (4.4.1) | node24 | v4 removed deprecated inputs/outputs (we pass none) |

## Decision
- Every action moves to the major above, pinned to the major tag (`@v7`, `@v6`, ...) as today.
- **setup-uv is the exception: `astral-sh/setup-uv@v10.4.2`.** Since v8.0.0 setup-uv publishes no
  major or minor tags (its v8.0.0 notes: immutable releases, against tj-actions-style tag hijacks),
  so `@v10` does not exist. The story's two conditions conflict for this one action; "current major
  on Node 24" wins over "pinned to a major". `@v7`, the last floating major, also runs on Node 24 but
  gets no more releases. An exact tag is what upstream recommends.
- No workflow input changes. setup-uv's cache is no longer pruned by default (v9); left as is,
  because the story allows no other change. If the Actions cache grows too large, add
  `prune-cache: true`.

## Revisit when
setup-uv releases a new major, or Dependabot for Actions is turned on (it would bump the exact tag).
