# EAR-B37 implementation report

Status: DONE
Summary: Changed the version after `@` on the ten `uses:` lines in ci.yml and image.yml, as in the brief's table. `amazon-ecr-login@v2` is unchanged.

Files changed:
- .github/workflows/ci.yml (changed): checkout v7, setup-uv v10.4.2, setup-node v7
- .github/workflows/image.yml (changed): checkout v7 (x2), buildx v4 (x2), build-push v7 (x2), configure-aws-credentials v6

Done when:
- Diff touches only ci.yml and image.yml, 10 insertions and 10 deletions (`git diff --stat`). Changed lines:
  - actions/checkout v4 to v7 (ci.yml, image.yml x2)
  - astral-sh/setup-uv v5 to v10.4.2
  - actions/setup-node v4 to v7
  - docker/setup-buildx-action v3 to v4 (x2)
  - docker/build-push-action v6 to v7 (x2)
  - aws-actions/configure-aws-credentials v4 to v6
- `grep -n "uses:"` shows the "To" column:
  - ci.yml:41 checkout@v7
  - ci.yml:50 setup-uv@v10.4.2
  - ci.yml:74 setup-node@v7
  - image.yml:68 checkout@v7
  - image.yml:108 setup-buildx-action@v4
  - image.yml:111 build-push-action@v7
  - image.yml:147 checkout@v7
  - image.yml:150 configure-aws-credentials@v6
  - image.yml:157 amazon-ecr-login@v2
  - image.yml:160 setup-buildx-action@v4
  - image.yml:164 build-push-action@v7
- `scripts/test.sh tests/test_shell_scripts.py` (narrowed): last line `== all checks passed`.
- PR CI with no Node 20 annotation: left to the orchestrator after the push.

Tests: scripts/test.sh tests/test_shell_scripts.py, 9 passed, 0 skipped, 0 failed
Migrations: none
Paid calls: none
Tests whose expected result changed: none
Deviations from the brief: none
Questions for the orchestrator: none
