# EAR-B37 review report

Verdict: PASS
Summary: The diff is exactly the ten `uses:` version changes in the brief's table: 10 lines across
ci.yml and image.yml, `amazon-ecr-login@v2` unchanged, and nothing else in any workflow (inputs,
comments, ordering and whitespace are unchanged; ci-gate.yml has no `uses:` and is untouched). Every
input still passed (`enable-cache`, `node-version`, `role-to-assume`, `aws-region`, `provenance`,
`sbom`, `cache-from/to type=gha`, `tags`) is one that decision 0026 checked against each
action's breaking changes. The deploy job keeps `id-token: write` for configure-aws-credentials@v6.

Findings:
- [Note] .github/workflows/ci.yml:50: `setup-uv@v10.4.2` is an exact tag, not a major. This is
  deliberate and recorded in decision 0026 (no floating tags exist since v8). It will not pick up
  fixes on its own. Bumping it is a manual job until Dependabot is turned on, which is out of scope.
- [Note] .github/workflows/ci.yml:50: since setup-uv v9, `prune-cache` defaults to false, so the
  uv cache saved to the Actions cache will grow more than before. Decision 0026 accepts this and
  names the fix (`prune-cache: true`) if it becomes a problem.
- [Note] .github/workflows/image.yml:108,160: the new buildx/build-push majors may not reuse the
  existing `type=gha` cache entries, so the first PR build and the first main build may be slow,
  cold builds. Expected, no action.
- [Note] The deploy-path steps (configure-aws-credentials@v6, ECR login, push, SSM deploy) run only
  on main, so the PR cannot test them. The first image run after merge is the real test (see
  below).

Invariants checked: none apply. EI-8 holds: no secrets or new env values were added. EI-3/EI-9
hold: no provider calls. EI-11 holds: no settings or runtime code changed.
For the orchestrator: `docs/checklists/after-merge.md` has no EAR-B37 entry yet, though the brief
says one was added and the story's done-when requires it. Before the story goes In Review, add a
check under EAR-B37 like this: "The first image.yml run on main after merge signs in to AWS
(configure-aws-credentials@v6), logs in to ECR, pushes `<sha>` and `latest`, and runs the SSM
deploy, with no Node 20 annotation. If it fails at the AWS step, revert the image.yml line to
`@v4` and rerun." On the PR, also confirm that CI, ci-gate and the PR image build show no Node 20
annotation, and record any annotations that remain in the summary (PLAN.md, Twelfth run).
